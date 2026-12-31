import hashlib
import json

from database import connect_db
from paper_config import PaperConfig
from paper_database import from_minor, to_minor
from paper_order_execution import load_order
from paper_fill_engine import apply_buy_fill
from paper_board_matcher import match_order
from paper_board_validation import validate_board
from pipeline_lock import exclusive_operation


def quote_key(board):

    level = board["Sell1"]

    from paper_risk_snapshot import normalize_time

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

    return "PAPER_BOARD:" + digest


@exclusive_operation
def execute_board_buy(order_id, board):

    with connect_db() as conn:

        conn.execute("BEGIN IMMEDIATE")

        order = load_order(conn, order_id)

        if order["status"] not in ("PENDING", "PARTIAL"):

            return {
                "matched": False,
                "reason": "ORDER_INACTIVE",
                "order_allowed": False
            }

        current = validate_board(
            order["symbol"],
            board
        )

        from paper_risk_snapshot import normalize_time

        if (
            normalize_time(board["Sell1"]["Time"])
            < normalize_time(order["updated_at"])
        ):
            return {
                "matched": False,
                "reason": "QUOTE_BEFORE_ORDER_UPDATE",
                "order_allowed": False
            }

        risk = conn.execute("""
            SELECT result_json
            FROM risk_items
            WHERE id = ?
        """, (order["risk_item_id"],)).fetchone()

        unit = json.loads(
            risk["result_json"]
        )["trading_unit"]

        result = match_order(
            side="BUY",
            order_type="LIMIT",
            remaining_quantity=(
                order["quantity"]
                - order["filled_quantity"]
            ),
            trading_unit=unit,
            board=board,
            limit_price=from_minor(order["limit_price"]),
            stop_price=from_minor(order["stop_price"])
        )

        if not result["matched"]:
            return result

        key = quote_key(board)

        exists = conn.execute("""
            SELECT id
            FROM paper_fills
            WHERE execution_key = ?
        """, (key,)).fetchone()

        if exists is not None:

            return {
                "matched": False,
                "reason": "QUOTE_ALREADY_USED",
                "order_allowed": False
            }

        fill = apply_buy_fill(
            conn,
            order_id,
            key,
            result["fill_quantity"],
            result["fill_price"],
            board=board
        )

        fill["matched"] = True

        return fill
