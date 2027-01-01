from paper_quote_identity import validate_quote_identity
import json
import re
import tempfile

from pathlib import Path

from database import connect_db, now
from paper_config import PaperConfig as C
from paper_database import to_minor, from_minor

from paper_order_manager import PaperOrderError

from paper_order_execution import (
    require_paper,
    load_order,
    load_account,
    transition,
    make_result
)

from paper_portfolio_integrity import verify_portfolio
from pipeline_lock import exclusive_operation


PRODUCTION_DB = (
    Path(__file__).resolve().parent
    / "data"
    / "kabuai.sqlite3"
).resolve()


def require_synthetic_database(conn):

    rows = conn.execute(
        "PRAGMA database_list"
    ).fetchall()

    main = next(
        (row for row in rows if row[1] == "main"),
        None
    )

    if main is None or not main[2]:

        raise PaperOrderError(
            "Temporary database required"
        )

    path = Path(main[2]).resolve()

    temp_root = Path(
        tempfile.gettempdir()
    ).resolve()

    if (
        path == PRODUCTION_DB
        or not path.is_relative_to(temp_root)
        or path.parent == temp_root
    ):

        raise PaperOrderError(
            "Synthetic fills prohibited in this database"
        )

    stat = path.stat()

    if stat.st_nlink != 1:

        raise PaperOrderError(
            "Linked database prohibited"
        )


def apply_buy_fill(
    conn,
    order_id,
    execution_key,
    quantity,
    price,
    *,
    board=None
):

    require_paper()

    source = "SYNTHETIC" if board is None else "PAPER_BOARD"

    if source == "SYNTHETIC":
        require_synthetic_database(conn)

    if not conn.in_transaction:

        raise PaperOrderError(
            "Active transaction required"
        )

    if (
        not isinstance(execution_key, str)
        or not re.fullmatch(
            (r"SYNTHETIC:[A-Za-z0-9:_-]{1,100}" if board is None else r"PAPER_BOARD:[a-f0-9]{64}"),
            execution_key
        )
    ):

        raise PaperOrderError(
            "Invalid synthetic execution key"
        )

    if type(quantity) is not int or quantity <= 0:

        raise PaperOrderError(
            "Invalid fill quantity"
        )

    fill_price = to_minor(price)

    if fill_price <= 0:

        raise PaperOrderError(
            "Invalid fill price"
        )

    verify_portfolio(conn)

    order = load_order(conn, order_id)
    account = load_account(conn)

    existing = conn.execute("""
        SELECT id
        FROM paper_fills
        WHERE execution_key = ?
    """, (execution_key,)).fetchone()

    if existing is not None:

        raise PaperOrderError(
            "Duplicate execution key"
        )

    if order["status"] not in (
        "PENDING", "PARTIAL"
    ):

        raise PaperOrderError(
            "Order is not active"
        )

    if (
        order["side"] != "BUY"
        or order["order_type"] != "LIMIT"
    ):

        raise PaperOrderError(
            "Unsupported order type"
        )

    risk = conn.execute("""
        SELECT result_json
        FROM risk_items
        WHERE id = ?
    """, (
        order["risk_item_id"],
    )).fetchone()

    if risk is None:

        raise PaperOrderError(
            "Missing risk item"
        )

    item = json.loads(
        risk["result_json"]
    )

    unit = item.get("trading_unit")

    if (
        type(unit) is not int
        or unit <= 0
        or quantity % unit != 0
    ):

        raise PaperOrderError(
            "Invalid trading unit"
        )

    remaining = (
        order["quantity"]
        - order["filled_quantity"]
    )

    if quantity > remaining:

        raise PaperOrderError(
            "Fill exceeds remaining quantity"
        )

    limit_price = order["limit_price"]

    if fill_price > limit_price:

        raise PaperOrderError(
            "Fill exceeds limit price"
        )

    if fill_price <= order["stop_price"]:

        raise PaperOrderError(
            "Fill price at or below planned stop"
        )

    gross = fill_price * quantity

    release = limit_price * quantity

    if (
        release > order["reserved_cash"]
        or release > account["reserved_cash"]
        or gross > account["cash_balance"]
    ):

        raise PaperOrderError(
            "Insufficient reserved cash"
        )

    new_cash = (
        account["cash_balance"] - gross
    )

    new_reserved = (
        account["reserved_cash"] - release
    )

    if not 0 <= new_reserved <= new_cash:

        raise PaperOrderError(
            "Invalid resulting cash balance"
        )

    new_filled = (
        order["filled_quantity"] + quantity
    )

    new_order_reserved = (
        order["reserved_cash"] - release
    )

    new_status = (
        "FILLED"
        if new_filled == order["quantity"]
        else "PARTIAL"
    )

    timestamp = now()

    quote = {
        "synthetic": True,
        "price": from_minor(fill_price),
        "quantity": quantity
    }

    quote_time = timestamp

    if board is not None:

        from paper_board_validation import validate_board

        current = validate_board(order["symbol"], board)

        validate_quote_identity(
            board,
            "BUY",
            execution_key,
            order
        )

        level = board["Sell1"]

        from market_validator import validate_age
        from risk_config import RiskConfig

        validate_age(
            level["Time"],
            current,
            RiskConfig.MAX_QUOTE_AGE_SECONDS
        )

        if (
            fill_price != to_minor(level["Price"])
            or quantity > level["Qty"]
        ):
            raise PaperOrderError("Board fill mismatch")

        quote = board
        quote_time = level["Time"]

    cursor = conn.execute("""
        INSERT INTO paper_fills (
            order_id,
            execution_key,
            quantity,
            price,
            gross_amount,
            fee,
            cash_delta,
            quote_time,
            executed_at,
            source,
            quote_json
        )
        VALUES (
            ?, ?, ?, ?, ?, 0, ?,
            ?, ?, ?, ?
        )
    """, (
        order_id,
        execution_key,
        quantity,
        fill_price,
        gross,
        -gross,
        quote_time,
        timestamp,
        source,
        json.dumps(
            quote,
            ensure_ascii=False,
            allow_nan=False
        )
    ))

    fill_id = cursor.lastrowid

    conn.execute("""
        UPDATE paper_accounts
        SET cash_balance = ?,
            reserved_cash = ?,
            updated_at = ?
        WHERE id = ?
    """, (
        new_cash,
        new_reserved,
        timestamp,
        C.ACCOUNT_ID
    ))

    conn.execute("""
        INSERT INTO paper_ledger (
            account_id,
            event_type,
            event_key,
            cash_delta,
            balance_after,
            reference_type,
            reference_id,
            created_at,
            description
        )
        VALUES (
            ?, 'BUY_FILL', ?, ?, ?,
            'PAPER_FILL', ?, ?,
            'Virtual buy fill'
        )
    """, (
        C.ACCOUNT_ID,
        f"FILL:{fill_id}",
        -gross,
        new_cash,
        fill_id,
        timestamp
    ))

    conn.execute("""
        INSERT INTO paper_positions (
            account_id,
            symbol,
            symbol_name,
            exchange,
            quantity,
            acquisition_cost,
            realized_pnl,
            opened_at,
            updated_at
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, 0, ?, ?
        )
        ON CONFLICT(
            account_id,
            symbol,
            exchange
        )
        DO UPDATE SET
            quantity =
                paper_positions.quantity
                + excluded.quantity,
            acquisition_cost =
                paper_positions.acquisition_cost
                + excluded.acquisition_cost,
            updated_at =
                excluded.updated_at
    """, (
        C.ACCOUNT_ID,
        order["symbol"],
        order["symbol_name"],
        order["exchange"],
        quantity,
        gross,
        timestamp,
        timestamp
    ))

    conn.execute("""
        UPDATE paper_orders
        SET filled_quantity = ?
        WHERE id = ?
    """, (
        new_filled,
        order_id
    ))

    transition(
        conn,
        order,
        new_status,
        new_order_reserved,
        "BUY_FILL",
        f"{source} fill {fill_id}"
    )

    verify_portfolio(conn)

    result = make_result(conn, order_id)

    result.update({
        "fill_id": fill_id,
        "execution_key": execution_key,
        "fill_quantity": quantity,
        "fill_price": from_minor(fill_price),
        "gross_amount": from_minor(gross),
        "released_cash": from_minor(release),
        "source": source
    })

    return result


@exclusive_operation
def execute_synthetic_fill(
    order_id,
    execution_key,
    quantity,
    price
):

    require_paper()

    with connect_db() as conn:

        require_synthetic_database(conn)

        conn.execute("BEGIN IMMEDIATE")

        return apply_buy_fill(
            conn,
            order_id,
            execution_key,
            quantity,
            price
        )
