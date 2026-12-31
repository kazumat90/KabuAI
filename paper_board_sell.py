import hashlib
import json

from database import connect_db
from paper_database import from_minor, to_minor
from paper_board_matcher import match_order
from paper_board_validation import validate_board
from paper_risk_snapshot import normalize_time
from paper_sell_engine import execute_sell_fill

from paper_sell_manager import (
    load_sell_order,
    get_trading_unit
)

from pipeline_lock import exclusive_operation


def sell_quote_key(board):

    level = board["Buy1"]

    payload = [
        board["Symbol"],
        board["Exchange"],
        normalize_time(level["Time"]).isoformat(),
        to_minor(level["Price"]),
        int(level["Qty"])
    ]

    digest = hashlib.sha256(
        json.dumps(payload).encode("utf-8")
    ).hexdigest()

    return "PAPER_BOARD:SELL:" + digest


def unmatched(reason):

    return {
        "matched": False,
        "reason": reason,
        "order_allowed": False
    }


@exclusive_operation
def execute_board_sell(order_id, board):

    with connect_db() as conn:

        order = load_sell_order(conn, order_id)

        if order["status"] not in (
            "PENDING", "PARTIAL"
        ):
            return unmatched("ORDER_INACTIVE")

        validate_board(order["symbol"], board)

        if (
            normalize_time(board["Buy1"]["Time"])
            < normalize_time(order["updated_at"])
        ):
            return unmatched("QUOTE_BEFORE_ORDER_UPDATE")

        unit = get_trading_unit(
            conn,
            order["symbol"],
            order["exchange"]
        )

        result = match_order(
            side="SELL",
            order_type=order["order_type"],
            remaining_quantity=order["reserved_quantity"],
            trading_unit=unit,
            board=board,
            limit_price=(
                from_minor(order["limit_price"])
                if order["limit_price"] is not None
                else None
            )
        )

        if not result["matched"]:
            return result

        key = sell_quote_key(board)

        existing = conn.execute("""
            SELECT id
            FROM paper_sell_fills
            WHERE execution_key = ?
        """, (key,)).fetchone()

        if existing is not None:
            return unmatched("QUOTE_ALREADY_USED")

    fill = execute_sell_fill(
        order_id,
        key,
        result["fill_quantity"],
        result["fill_price"],
        board=board
    )

    fill["matched"] = True

    return fill
