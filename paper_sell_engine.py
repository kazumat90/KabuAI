from paper_quote_identity import validate_quote_identity
import json
import re

from database import connect_db, now
from paper_config import PaperConfig as C
from paper_database import to_minor, from_minor

from paper_order_manager import PaperOrderError

from paper_order_execution import (
    require_paper,
    load_account
)

from paper_fill_engine import require_synthetic_database

from paper_sell_manager import (
    load_sell_order,
    load_position,
    get_trading_unit,
    verify_sell_state,
    record_event,
    make_sell_result
)

from paper_sell_accounting import (
    calculate_sell_accounting,
    require_integer
)

from pipeline_lock import exclusive_operation


@exclusive_operation
def execute_sell_fill(
    order_id,
    execution_key,
    quantity,
    price,
    *,
    board=None
):

    require_paper()

    source = "SYNTHETIC" if board is None else "PAPER_BOARD"

    if (
        not isinstance(execution_key, str)
        or not re.fullmatch(
            (r"SYNTHETIC:SELL:[A-Za-z0-9:_-]{1,100}" if board is None else r"PAPER_BOARD:SELL:[a-f0-9]{64}"),
            execution_key
        )
    ):
        raise PaperOrderError("Invalid execution key")

    if type(quantity) is not int or quantity <= 0:
        raise PaperOrderError("Invalid fill quantity")

    fill_price = to_minor(price)

    if fill_price <= 0:
        raise PaperOrderError("Invalid fill price")

    with connect_db() as conn:

        if board is None:
            require_synthetic_database(conn)

        conn.execute("BEGIN IMMEDIATE")

        verify_sell_state(conn)

        order = load_sell_order(conn, order_id)
        account = load_account(conn)

        if order["status"] not in ("PENDING", "PARTIAL"):
            raise PaperOrderError("Sell order is not active")

        for table in ("paper_fills", "paper_sell_fills"):

            existing = conn.execute(
                f"SELECT id FROM {table} WHERE execution_key = ?",
                (execution_key,)
            ).fetchone()

            if existing is not None:
                raise PaperOrderError("Duplicate execution key")

        position = load_position(
            conn,
            order["symbol"],
            order["exchange"]
        )

        unit = get_trading_unit(
            conn,
            order["symbol"],
            order["exchange"]
        )

        if quantity % unit != 0:
            raise PaperOrderError("Invalid trading unit")

        if quantity > order["reserved_quantity"]:
            raise PaperOrderError("Fill exceeds reserved quantity")

        if quantity > position["quantity"]:
            raise PaperOrderError("Fill exceeds position")

        if (
            order["order_type"] == "LIMIT"
            and fill_price < order["limit_price"]
        ):
            raise PaperOrderError("Fill below limit price")

        result = calculate_sell_accounting(
            position["quantity"],
            position["acquisition_cost"],
            quantity,
            fill_price,
            fee=0
        )

        new_cash = (
            account["cash_balance"]
            + result["cash_delta"]
        )

        require_integer(new_cash, "cash balance")

        account_pnl = (
            account["realized_pnl"]
            + result["realized_pnl"]
        )

        position_pnl = (
            position["realized_pnl"]
            + result["realized_pnl"]
        )

        require_integer(abs(account_pnl), "account PnL")
        require_integer(abs(position_pnl), "position PnL")

        filled = order["filled_quantity"] + quantity
        reserved = order["reserved_quantity"] - quantity

        status = (
            "FILLED"
            if filled == order["quantity"]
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
            from paper_risk_snapshot import normalize_time

            validate_board(order["symbol"], board)

            validate_quote_identity(
                board,
                "SELL",
                execution_key,
                order
            )

            level = board["Buy1"]

            if (
                fill_price != to_minor(level["Price"])
                or quantity > level["Qty"]
                or normalize_time(level["Time"])
                   < normalize_time(order["updated_at"])
            ):
                raise PaperOrderError("Board fill mismatch")

            quote = board
            quote_time = level["Time"]

        cursor = conn.execute("""
            INSERT INTO paper_sell_fills (
                sell_order_id,
                execution_key,
                quantity,
                price,
                gross_amount,
                fee,
                acquisition_cost,
                cash_delta,
                realized_pnl,
                quote_time,
                executed_at,
                source,
                quote_json
            )
            VALUES (
                ?, ?, ?, ?, ?, 0, ?, ?, ?,
                ?, ?, ?, ?
            )
        """, (
            order_id,
            execution_key,
            quantity,
            fill_price,
            result["gross_amount"],
            result["allocated_cost"],
            result["cash_delta"],
            result["realized_pnl"],
            quote_time,
            timestamp,
            source,
            json.dumps(quote, allow_nan=False)
        ))

        fill_id = cursor.lastrowid

        conn.execute("""
            UPDATE paper_accounts
            SET cash_balance = ?,
                realized_pnl = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            new_cash,
            account_pnl,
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
                ?, 'SELL_FILL', ?, ?, ?,
                'PAPER_SELL_FILL', ?, ?,
                'Virtual sell fill'
            )
        """, (
            C.ACCOUNT_ID,
            f"SELL_FILL:{fill_id}",
            result["cash_delta"],
            new_cash,
            fill_id,
            timestamp
        ))

        conn.execute("""
            UPDATE paper_positions
            SET quantity = ?,
                acquisition_cost = ?,
                realized_pnl = ?,
                updated_at = ?
            WHERE account_id = ?
              AND symbol = ?
              AND exchange = ?
        """, (
            result["remaining_quantity"],
            result["remaining_cost"],
            position_pnl,
            timestamp,
            C.ACCOUNT_ID,
            order["symbol"],
            order["exchange"]
        ))

        cursor = conn.execute("""
            UPDATE paper_sell_orders
            SET filled_quantity = ?,
                reserved_quantity = ?,
                status = ?,
                updated_at = ?
            WHERE id = ?
              AND status = ?
        """, (
            filled,
            reserved,
            status,
            timestamp,
            order_id,
            order["status"]
        ))

        if cursor.rowcount != 1:
            raise PaperOrderError("Sell order state changed")

        record_event(
            conn,
            order_id,
            order["status"],
            status,
            "SELL_FILL",
            f"{source} sell fill {fill_id}"
        )

        verify_sell_state(conn)

        response = make_sell_result(conn, order_id)

        response.update({
            "fill_id": fill_id,
            "execution_key": execution_key,
            "fill_quantity": quantity,
            "fill_price": from_minor(fill_price),
            "gross_amount": from_minor(result["gross_amount"]),
            "acquisition_cost": from_minor(result["allocated_cost"]),
            "realized_pnl": from_minor(result["realized_pnl"]),
            "cash_balance": from_minor(new_cash),
            "source": source
        })

        return response


def execute_synthetic_sell(
    order_id,
    execution_key,
    quantity,
    price
):

    return execute_sell_fill(
        order_id,
        execution_key,
        quantity,
        price
    )
