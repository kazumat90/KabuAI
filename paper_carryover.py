import uuid

from database import connect_db
from paper_config import PaperConfig as C
from paper_order_execution import require_paper
from paper_sell_manager import (
    create_sell_order,
    activate_sell_order
)
from paper_session_cleanup import cleanup_session
from paper_board_validation import is_market_open
from pipeline_lock import exclusive_operation


@exclusive_operation
def prepare_recovery_exits():

    require_paper()

    if not is_market_open():
        raise RuntimeError("Market is closed")

    cleanup = cleanup_session()

    with connect_db() as conn:

        positions = conn.execute("""
            SELECT symbol, exchange, quantity
            FROM paper_positions
            WHERE account_id = ?
              AND quantity > 0
            ORDER BY symbol, exchange
        """, (C.ACCOUNT_ID,)).fetchall()

    orders = []

    for position in positions:

        order = create_sell_order(
            symbol=position["symbol"],
            exchange=position["exchange"],
            quantity=position["quantity"],
            client_order_id=(
                "PAPER:SELL:RECOVERY:"
                + uuid.uuid4().hex
            ),
            order_type="MARKET",
            reason="END_OF_DAY",
            market_paper=True
        )

        activated = activate_sell_order(
            order["sell_order_id"],
            market_paper=True
        )

        if activated["status"] != "PENDING":
            raise RuntimeError(
                "Recovery sell activation failed"
            )

        orders.append(activated)

    return {
        "event": "RECOVERY_EXITS_PREPARED",
        "mode": "PAPER",
        "cleanup": cleanup,
        "sell_order_count": len(orders),
        "sell_orders": orders,
        "order_allowed": False
    }
