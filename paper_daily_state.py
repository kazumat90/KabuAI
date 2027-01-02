from database import connect_db
from paper_config import PaperConfig as C
from paper_risk_snapshot import normalize_time
from market_calendar import japan_time


def has_carryover(current=None):

    today = japan_time(current).date()

    with connect_db() as conn:

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        rows = conn.execute("""
            SELECT
                o.symbol,
                o.exchange,
                f.quantity AS delta,
                f.executed_at
            FROM paper_fills f
            JOIN paper_orders o
                ON o.id = f.order_id
            WHERE o.account_id = ?

            UNION ALL

            SELECT
                o.symbol,
                o.exchange,
                -f.quantity AS delta,
                f.executed_at
            FROM paper_sell_fills f
            JOIN paper_sell_orders o
                ON o.id = f.sell_order_id
            WHERE o.account_id = ?
        """, (
            C.ACCOUNT_ID,
            C.ACCOUNT_ID
        )).fetchall()

        quantities = {}

        for row in rows:

            if normalize_time(
                row["executed_at"]
            ).date() >= today:

                continue

            key = (
                row["symbol"],
                row["exchange"]
            )

            quantities[key] = (
                quantities.get(key, 0)
                + row["delta"]
            )

        return any(
            quantity > 0
            for quantity in quantities.values()
        )


def select_daily_action(
    summary,
    *,
    trading_day,
    market_open,
    morning_window,
    after_close,
    carryover
):

    if summary["status"] not in (
        "FLAT", "UNSETTLED"
    ):
        raise RuntimeError("Invalid session status")

    if not trading_day or after_close:
        return "CLEANUP"

    if summary["status"] == "UNSETTLED":

        if not market_open:
            return "WAIT"

        if carryover or summary["pending_sells"] > 0:
            return "LIQUIDATE"

        return "RECOVER"

    if morning_window:
        return "NORMAL"

    return "SKIP"
