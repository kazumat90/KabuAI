from paper_database import to_minor
from paper_risk_snapshot import build_account_snapshot
from paper_order_risk_guard import evaluate_order_batch


def revalidate_orders(conn, orders):

    snapshot = build_account_snapshot(conn)

    if snapshot["position_count"] > 0:

        return {
            "eligible": False,
            "reasons": [
                "Existing positions require market valuation"
            ],
            "order_allowed": False
        }

    pending = conn.execute("""
        SELECT symbol, quantity, filled_quantity,
               limit_price, stop_price
        FROM paper_orders
        WHERE account_id = ?
          AND side = 'BUY'
          AND status IN ('PENDING', 'PARTIAL')
    """, (snapshot["account_id"],)).fetchall()

    pending_risk = sum(
        (row["quantity"] - row["filled_quantity"])
        * (row["limit_price"] - row["stop_price"])
        for row in pending
    )

    return evaluate_order_batch(
        equity=to_minor(snapshot["book_equity"]),
        available_cash=to_minor(
            snapshot["available_cash"]
        ),
        current_exposure=to_minor(
            snapshot["committed_exposure"]
        ),
        daily_risk_used=(
            to_minor(snapshot["daily_realized_loss"])
            + pending_risk
        ),
        occupied_symbols=[
            row["symbol"] for row in pending
        ],
        orders=orders
    )
