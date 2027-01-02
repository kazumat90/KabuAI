from database import connect_db
from paper_config import PaperConfig as C
from paper_order_execution import require_paper
from paper_exit_service import cancel_pending_buys
from paper_sell_manager import (
    cancel_sell_order,
    verify_sell_state
)
from paper_session_summary import get_session_summary
from pipeline_lock import exclusive_operation


@exclusive_operation
def cleanup_session():

    require_paper()

    with connect_db() as conn:

        conn.execute("BEGIN")

        verify_sell_state(conn)

        sells = conn.execute("""
            SELECT id
            FROM paper_sell_orders
            WHERE account_id = ?
              AND status IN (
                  'CREATED',
                  'PENDING',
                  'PARTIAL'
              )
            ORDER BY id
        """, (C.ACCOUNT_ID,)).fetchall()

    cancelled_buys = cancel_pending_buys()

    cancelled_sells = []

    for order in sells:

        cancelled_sells.append(
            cancel_sell_order(
                order["id"],
                market_paper=True
            )
        )

    with connect_db() as conn:

        conn.execute("BEGIN")

        verify_sell_state(conn)

    return {
        "event": "SESSION_CLEANUP",
        "mode": "PAPER",
        "cancelled_buy_count": len(cancelled_buys),
        "cancelled_sell_count": len(cancelled_sells),
        "summary": get_session_summary(),
        "order_allowed": False
    }
