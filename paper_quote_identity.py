import hashlib
import json

from paper_risk_snapshot import normalize_time
from paper_order_manager import PaperOrderError


def make_quote_key(board, side):

    if side not in ("BUY", "SELL"):
        raise PaperOrderError("Invalid quote side")

    level_name = (
        "Sell1" if side == "BUY" else "Buy1"
    )

    level = board[level_name]

    payload = [
        board["Symbol"],
        board["Exchange"],
        side,
        normalize_time(level["Time"]).isoformat()
    ]

    digest = hashlib.sha256(
        json.dumps(
            payload,
            separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()

    prefix = (
        "PAPER_BOARD:"
        if side == "BUY"
        else "PAPER_BOARD:SELL:"
    )

    return prefix + digest


def validate_quote_identity(
    board,
    side,
    execution_key,
    order
):

    if (
        board["Symbol"] != order["symbol"]
        or board["Exchange"] != order["exchange"]
    ):
        raise PaperOrderError(
            "Quote instrument mismatch"
        )

    expected = make_quote_key(board, side)

    if execution_key != expected:
        raise PaperOrderError(
            "Quote execution key mismatch"
        )

    level_name = (
        "Sell1" if side == "BUY" else "Buy1"
    )

    quote_time = normalize_time(
        board[level_name]["Time"]
    )

    order_time = normalize_time(
        order["updated_at"]
    )

    if quote_time < order_time:
        raise PaperOrderError(
            "Quote before order update"
        )

    if quote_time.date() != normalize_time(
        order["created_at"]
    ).date():
        raise PaperOrderError(
            "Quote and order date mismatch"
        )

    return expected
