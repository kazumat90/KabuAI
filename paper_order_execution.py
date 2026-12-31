from database import connect_db, now
from config import Config
from paper_config import PaperConfig as C
from paper_database import from_minor

from paper_order_manager import (
    PaperOrderError,
    validate_order_source,
    validate_item
)

from pipeline_lock import exclusive_operation


def require_paper():

    if (
        C.MODE != "PAPER"
        or Config.TRADING_MODE != "PAPER"
    ):
        raise PaperOrderError(
            "PAPER mode required"
        )


def load_order(conn, order_id):

    if type(order_id) is not int or order_id <= 0:

        raise PaperOrderError(
            "Invalid order ID"
        )

    row = conn.execute("""
        SELECT *
        FROM paper_orders
        WHERE id = ?
          AND account_id = ?
          AND mode = 'PAPER'
    """, (order_id, C.ACCOUNT_ID)).fetchone()

    if row is None:

        raise PaperOrderError(
            "Order not found"
        )

    return row


def load_account(conn):

    account = conn.execute("""
        SELECT *
        FROM paper_accounts
        WHERE id = ?
          AND mode = 'PAPER'
    """, (C.ACCOUNT_ID,)).fetchone()

    if account is None:

        raise PaperOrderError(
            "Paper account not found"
        )

    return account


def verify_reservations(conn):

    account = load_account(conn)

    rows = conn.execute("""
        SELECT *
        FROM paper_orders
        WHERE account_id = ?
    """, (C.ACCOUNT_ID,)).fetchall()

    total = 0

    for row in rows:

        if row["status"] in ("PENDING", "PARTIAL"):

            if (
                row["side"] != "BUY"
                or row["order_type"] != "LIMIT"
                or row["limit_price"] is None
                or row["limit_price"] <= 0
            ):

                raise PaperOrderError(
                    "Unsupported active order"
                )

            remaining = (
                row["quantity"]
                - row["filled_quantity"]
            )

            if remaining <= 0:

                raise PaperOrderError(
                    "Invalid remaining quantity"
                )

            expected = (
                remaining * row["limit_price"]
            )

            if row["reserved_cash"] != expected:

                raise PaperOrderError(
                    "Order reservation mismatch"
                )

        elif row["reserved_cash"] != 0:

            raise PaperOrderError(
                "Inactive order has reservation"
            )

        total += row["reserved_cash"]

    if total != account["reserved_cash"]:

        raise PaperOrderError(
            "Account reservation mismatch"
        )

    if not 0 <= total <= account["cash_balance"]:

        raise PaperOrderError(
            "Invalid reserved cash"
        )

    return True


def verify_cash_ledger(conn):

    account = load_account(conn)

    rows = conn.execute("""
        SELECT *
        FROM paper_ledger
        WHERE account_id = ?
        ORDER BY id
    """, (C.ACCOUNT_ID,)).fetchall()

    if not rows:

        raise PaperOrderError(
            "Missing cash ledger"
        )

    if (
        rows[0]["event_type"] != "INITIAL_CAPITAL"
        or rows[0]["cash_delta"]
            != account["initial_capital"]
    ):

        raise PaperOrderError(
            "Invalid initial capital"
        )

    balance = 0

    for index, row in enumerate(rows):

        if (
            index > 0
            and row["event_type"] == "INITIAL_CAPITAL"
        ):

            raise PaperOrderError(
                "Duplicate initial capital"
            )

        balance += row["cash_delta"]

        if (
            balance < 0
            or balance != row["balance_after"]
        ):

            raise PaperOrderError(
                "Cash ledger mismatch"
            )

    if balance != account["cash_balance"]:

        raise PaperOrderError(
            "Cash balance mismatch"
        )


def transition(
    conn,
    order,
    new_status,
    reserved,
    event_type,
    description
):

    timestamp = now()

    cursor = conn.execute("""
        UPDATE paper_orders
        SET status = ?,
            reserved_cash = ?,
            updated_at = ?
        WHERE id = ?
          AND status = ?
    """, (
        new_status,
        reserved,
        timestamp,
        order["id"],
        order["status"]
    ))

    if cursor.rowcount != 1:

        raise PaperOrderError(
            "Order state changed"
        )

    conn.execute("""
        INSERT INTO paper_order_events (
            order_id,
            previous_status,
            new_status,
            event_type,
            created_at,
            description
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        order["id"],
        order["status"],
        new_status,
        event_type,
        timestamp,
        description
    ))


def make_result(conn, order_id):

    order = load_order(conn, order_id)
    account = load_account(conn)

    return {
        "order_id": order_id,
        "symbol": order["symbol"],
        "status": order["status"],
        "mode": "PAPER",
        "quantity": order["quantity"],
        "filled_quantity": order["filled_quantity"],
        "order_reserved_cash": from_minor(
            order["reserved_cash"]
        ),
        "account_reserved_cash": from_minor(
            account["reserved_cash"]
        ),
        "cash_balance": from_minor(
            account["cash_balance"]
        ),
        "available_cash": from_minor(
            account["cash_balance"]
            - account["reserved_cash"]
        ),
        "order_allowed": False
    }


@exclusive_operation
def activate_order(order_id, *, enforce_risk=False):

    require_paper()

    with connect_db() as conn:

        conn.execute("BEGIN IMMEDIATE")

        verify_cash_ledger(conn)
        verify_reservations(conn)

        order = load_order(conn, order_id)

        if order["status"] != "CREATED":

            raise PaperOrderError(
                "CREATED order required"
            )

        if (
            order["side"] != "BUY"
            or order["order_type"] != "LIMIT"
            or order["filled_quantity"] != 0
            or order["reserved_cash"] != 0
        ):

            raise PaperOrderError(
                "Invalid order plan"
            )

        item = conn.execute("""
            SELECT *
            FROM risk_items
            WHERE id = ?
        """, (
            order["risk_item_id"],
        )).fetchone()

        if item is None:

            raise PaperOrderError(
                "Risk item not found"
            )

        run, current = validate_order_source(
            conn,
            item["risk_run_id"]
        )

        quantity, entry, stop, target, required = (
            validate_item(item, current)
        )

        if (
            order["symbol"] != item["symbol"]
            or order["exchange"] != 1
            or order["quantity"] != quantity
            or order["limit_price"] != entry
            or order["stop_price"] != stop
            or order["target_price"] != target
        ):

            raise PaperOrderError(
                "Order source mismatch"
            )

        account = load_account(conn)

        available = (
            account["cash_balance"]
            - account["reserved_cash"]
        )

        if enforce_risk:

            from paper_order_revalidation import revalidate_orders

            result = revalidate_orders(
                conn,
                [{
                    "symbol": order["symbol"],
                    "quantity": quantity,
                    "entry_price": entry,
                    "stop_price": stop
                }]
            )

            if not result["eligible"]:

                transition(
                    conn,
                    order,
                    "REJECTED",
                    0,
                    "RISK_REJECTED",
                    "; ".join(result["reasons"])
                )

                verify_reservations(conn)

                return make_result(conn, order_id)

        if required > available:

            transition(
                conn,
                order,
                "REJECTED",
                0,
                "INSUFFICIENT_CASH",
                "Insufficient available cash"
            )

            verify_reservations(conn)

            return make_result(conn, order_id)

        cursor = conn.execute("""
            UPDATE paper_accounts
            SET reserved_cash = reserved_cash + ?,
                updated_at = ?
            WHERE id = ?
              AND cash_balance - reserved_cash >= ?
        """, (
            required,
            now(),
            C.ACCOUNT_ID,
            required
        ))

        if cursor.rowcount != 1:

            raise PaperOrderError(
                "Cash reservation failed"
            )

        transition(
            conn,
            order,
            "PENDING",
            required,
            "CASH_RESERVED",
            "Virtual cash reserved"
        )

        verify_cash_ledger(conn)
        verify_reservations(conn)

        return make_result(conn, order_id)


@exclusive_operation
def cancel_order(order_id):

    require_paper()

    with connect_db() as conn:

        conn.execute("BEGIN IMMEDIATE")

        verify_cash_ledger(conn)
        verify_reservations(conn)

        order = load_order(conn, order_id)

        if order["status"] not in (
            "CREATED", "PENDING", "PARTIAL"
        ):

            raise PaperOrderError(
                "Order cannot be cancelled"
            )

        filled = order["filled_quantity"]

        if order["status"] == "PARTIAL":

            if not 0 < filled < order["quantity"]:

                raise PaperOrderError(
                    "Invalid partial fill quantity"
                )

            from paper_portfolio_integrity import (
                verify_portfolio
            )

            verify_portfolio(conn)

        elif filled != 0:

            raise PaperOrderError(
                "Unexpected filled quantity"
            )

        reserved = order["reserved_cash"]

        if reserved > 0:

            cursor = conn.execute("""
                UPDATE paper_accounts
                SET reserved_cash = reserved_cash - ?,
                    updated_at = ?
                WHERE id = ?
                  AND reserved_cash >= ?
            """, (
                reserved,
                now(),
                C.ACCOUNT_ID,
                reserved
            ))

            if cursor.rowcount != 1:

                raise PaperOrderError(
                    "Cash release failed"
                )

        transition(
            conn,
            order,
            "CANCELLED",
            0,
            "ORDER_CANCELLED",
            "Virtual order cancelled"
        )

        verify_cash_ledger(conn)
        verify_reservations(conn)

        return make_result(conn, order_id)


def check_order_integrity():

    require_paper()

    with connect_db() as conn:

        conn.execute("BEGIN")

        verify_cash_ledger(conn)
        verify_reservations(conn)

        return True
