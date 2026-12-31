import json
import re

from database import connect_db, now
from paper_config import PaperConfig as C
from paper_database import to_minor, from_minor
from paper_order_manager import PaperOrderError

from paper_order_execution import require_paper
from paper_fill_engine import require_synthetic_database
from paper_portfolio_integrity import verify_portfolio
from pipeline_lock import exclusive_operation


def load_sell_order(conn, order_id):

    if type(order_id) is not int or order_id <= 0:
        raise PaperOrderError("Invalid sell order ID")

    row = conn.execute("""
        SELECT *
        FROM paper_sell_orders
        WHERE id = ?
          AND account_id = ?
          AND mode = 'PAPER'
    """, (order_id, C.ACCOUNT_ID)).fetchone()

    if row is None:
        raise PaperOrderError("Sell order not found")

    return row


def load_position(conn, symbol, exchange=1):

    row = conn.execute("""
        SELECT *
        FROM paper_positions
        WHERE account_id = ?
          AND symbol = ?
          AND exchange = ?
    """, (
        C.ACCOUNT_ID,
        symbol,
        exchange
    )).fetchone()

    if row is None:
        raise PaperOrderError("Position not found")

    return row


def get_trading_unit(conn, symbol, exchange):

    rows = conn.execute("""
        SELECT DISTINCT r.result_json
        FROM paper_orders AS o
        JOIN risk_items AS r
            ON r.id = o.risk_item_id
        WHERE o.account_id = ?
          AND o.symbol = ?
          AND o.exchange = ?
          AND o.side = 'BUY'
          AND o.filled_quantity > 0
    """, (
        C.ACCOUNT_ID,
        symbol,
        exchange
    )).fetchall()

    units = set()

    for row in rows:

        unit = json.loads(
            row["result_json"]
        ).get("trading_unit")

        if type(unit) is not int or unit <= 0:
            raise PaperOrderError("Invalid trading unit")

        units.add(unit)

    if len(units) != 1:
        raise PaperOrderError(
            "Trading unit cannot be determined"
        )

    return units.pop()


def get_reserved_quantity(conn, symbol, exchange=1):

    return conn.execute("""
        SELECT COALESCE(SUM(reserved_quantity), 0)
        FROM paper_sell_orders
        WHERE account_id = ?
          AND symbol = ?
          AND exchange = ?
          AND status IN ('PENDING', 'PARTIAL')
    """, (
        C.ACCOUNT_ID,
        symbol,
        exchange
    )).fetchone()[0]


def verify_sell_reservations(conn):

    rows = conn.execute("""
        SELECT
            p.symbol,
            p.exchange,
            p.quantity,
            COALESCE(SUM(o.reserved_quantity), 0)
                AS reserved
        FROM paper_positions AS p
        LEFT JOIN paper_sell_orders AS o
            ON o.account_id = p.account_id
            AND o.symbol = p.symbol
            AND o.exchange = p.exchange
        WHERE p.account_id = ?
        GROUP BY
            p.account_id,
            p.symbol,
            p.exchange,
            p.quantity
    """, (C.ACCOUNT_ID,)).fetchall()

    for row in rows:

        if not 0 <= row["reserved"] <= row["quantity"]:

            raise PaperOrderError(
                "Sell reservation exceeds position"
            )

    return True


def verify_sell_state(conn):

    verify_portfolio(conn)
    verify_sell_reservations(conn)

    count = conn.execute("""
        SELECT COUNT(*)
        FROM paper_sell_fills AS f
        JOIN paper_sell_orders AS o
            ON o.id = f.sell_order_id
        WHERE o.account_id = ?
    """, (C.ACCOUNT_ID,)).fetchone()[0]

    if count != 0:

        raise PaperOrderError(
            "Sell fills not supported yet"
        )

    count = conn.execute("""
        SELECT COUNT(*)
        FROM paper_sell_orders
        WHERE account_id = ?
          AND filled_quantity != 0
    """, (C.ACCOUNT_ID,)).fetchone()[0]

    if count != 0:

        raise PaperOrderError(
            "Unexpected sell fill quantity"
        )

    return True


def record_event(
    conn,
    order_id,
    previous_status,
    new_status,
    event_type,
    description
):

    conn.execute("""
        INSERT INTO paper_sell_events (
            sell_order_id,
            previous_status,
            new_status,
            event_type,
            created_at,
            description
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        order_id,
        previous_status,
        new_status,
        event_type,
        now(),
        description
    ))


def transition_sell(
    conn,
    order,
    status,
    reserved,
    event_type,
    description
):

    cursor = conn.execute("""
        UPDATE paper_sell_orders
        SET status = ?,
            reserved_quantity = ?,
            updated_at = ?
        WHERE id = ?
          AND account_id = ?
          AND status = ?
    """, (
        status,
        reserved,
        now(),
        order["id"],
        C.ACCOUNT_ID,
        order["status"]
    ))

    if cursor.rowcount != 1:
        raise PaperOrderError("Sell order state changed")

    record_event(
        conn,
        order["id"],
        order["status"],
        status,
        event_type,
        description
    )


def make_sell_result(conn, order_id):

    order = load_sell_order(conn, order_id)

    position = load_position(
        conn,
        order["symbol"],
        order["exchange"]
    )

    reserved = get_reserved_quantity(
        conn,
        order["symbol"],
        order["exchange"]
    )

    return {
        "sell_order_id": order_id,
        "symbol": order["symbol"],
        "exchange": order["exchange"],
        "status": order["status"],
        "mode": "PAPER",
        "quantity": order["quantity"],
        "filled_quantity": order["filled_quantity"],
        "reserved_quantity": order["reserved_quantity"],
        "position_quantity": position["quantity"],
        "total_reserved_quantity": reserved,
        "available_quantity": position["quantity"] - reserved,
        "order_allowed": False
    }


@exclusive_operation
def create_sell_order(
    symbol,
    quantity,
    client_order_id,
    order_type="LIMIT",
    limit_price=None,
    reason="MANUAL",
    exchange=1
):

    require_paper()

    if (
        not isinstance(symbol, str)
        or not re.fullmatch(r"[0-9A-Z]{4}", symbol)
    ):
        raise PaperOrderError("Invalid symbol")

    if type(exchange) is not int or exchange != 1:
        raise PaperOrderError("Invalid exchange")

    if type(quantity) is not int or quantity <= 0:
        raise PaperOrderError("Invalid quantity")

    if (
        not isinstance(client_order_id, str)
        or not re.fullmatch(
            r"SYNTHETIC:SELL:[A-Za-z0-9:_-]{1,100}",
            client_order_id
        )
    ):
        raise PaperOrderError("Invalid client order ID")

    if reason not in (
        "MANUAL",
        "STOP_LOSS",
        "TAKE_PROFIT",
        "END_OF_DAY"
    ):
        raise PaperOrderError("Invalid sell reason")

    if order_type == "LIMIT":

        price = to_minor(limit_price)

        if price <= 0:
            raise PaperOrderError("Invalid limit price")

    elif order_type == "MARKET":

        if limit_price is not None:
            raise PaperOrderError(
                "Market order cannot have limit price"
            )

        price = None

    else:
        raise PaperOrderError("Invalid order type")

    with connect_db() as conn:

        require_synthetic_database(conn)
        conn.execute("BEGIN IMMEDIATE")

        verify_sell_state(conn)

        position = load_position(conn, symbol, exchange)

        unit = get_trading_unit(conn, symbol, exchange)

        if quantity % unit != 0:
            raise PaperOrderError("Invalid trading unit")

        if quantity > position["quantity"]:
            raise PaperOrderError(
                "Sell quantity exceeds position"
            )

        existing = conn.execute("""
            SELECT id
            FROM paper_sell_orders
            WHERE client_order_id = ?
        """, (client_order_id,)).fetchone()

        if existing is not None:
            raise PaperOrderError("Duplicate sell order")

        timestamp = now()

        cursor = conn.execute("""
            INSERT INTO paper_sell_orders (
                account_id,
                symbol,
                exchange,
                client_order_id,
                quantity,
                order_type,
                limit_price,
                reason,
                status,
                created_at,
                updated_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?,
                'CREATED', ?, ?
            )
        """, (
            C.ACCOUNT_ID,
            symbol,
            exchange,
            client_order_id,
            quantity,
            order_type,
            price,
            reason,
            timestamp,
            timestamp
        ))

        order_id = cursor.lastrowid

        record_event(
            conn,
            order_id,
            None,
            "CREATED",
            "SELL_CREATED",
            "Synthetic sell order created"
        )

        verify_sell_state(conn)

        return make_sell_result(conn, order_id)


@exclusive_operation
def activate_sell_order(order_id):

    require_paper()

    with connect_db() as conn:

        require_synthetic_database(conn)
        conn.execute("BEGIN IMMEDIATE")

        verify_sell_state(conn)

        order = load_sell_order(conn, order_id)

        if order["status"] != "CREATED":
            raise PaperOrderError(
                "CREATED sell order required"
            )

        position = load_position(
            conn,
            order["symbol"],
            order["exchange"]
        )

        reserved = get_reserved_quantity(
            conn,
            order["symbol"],
            order["exchange"]
        )

        unit = get_trading_unit(
            conn,
            order["symbol"],
            order["exchange"]
        )

        if order["quantity"] % unit != 0:
            raise PaperOrderError("Invalid trading unit")

        available = position["quantity"] - reserved

        if order["quantity"] > available:

            transition_sell(
                conn,
                order,
                "REJECTED",
                0,
                "INSUFFICIENT_POSITION",
                "Insufficient available shares"
            )

        else:

            transition_sell(
                conn,
                order,
                "PENDING",
                order["quantity"],
                "SHARES_RESERVED",
                "Virtual shares reserved"
            )

        verify_sell_state(conn)

        return make_sell_result(conn, order_id)


@exclusive_operation
def cancel_sell_order(order_id):

    require_paper()

    with connect_db() as conn:

        require_synthetic_database(conn)
        conn.execute("BEGIN IMMEDIATE")

        verify_sell_state(conn)

        order = load_sell_order(conn, order_id)

        if order["status"] not in (
            "CREATED", "PENDING"
        ):
            raise PaperOrderError(
                "Sell order cannot be cancelled"
            )

        transition_sell(
            conn,
            order,
            "CANCELLED",
            0,
            "SELL_CANCELLED",
            "Virtual share reservation released"
        )

        verify_sell_state(conn)

        return make_sell_result(conn, order_id)
