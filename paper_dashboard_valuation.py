from market_calendar import japan_time
from paper_risk_snapshot import normalize_time
from paper_valuation_database import load_valuation_history
from paper_config import PaperConfig as C


MAX_VALUATION_AGE = 30


def attach_valuation(conn, account, positions):

    history = load_valuation_history(conn)

    account["market_equity"] = None
    account["market_value"] = None
    account["unrealized_pnl"] = None
    account["valuation_status"] = "UNAVAILABLE"
    account["valuation_at"] = None

    for position in positions:

        position["current_price"] = None
        position["market_value"] = None
        position["unrealized_pnl"] = None
        position["unrealized_pnl_rate"] = None

    if not positions:

        account["market_equity"] = account["cash_balance"]
        account["market_value"] = 0
        account["unrealized_pnl"] = 0
        account["valuation_status"] = "FLAT"

        return history

    if not history:
        return history

    latest = history[0]

    account["valuation_at"] = latest["captured_at"]

    ledger_id = conn.execute("""
        SELECT COALESCE(MAX(id), 0)
        FROM paper_ledger
        WHERE account_id = ?
    """, (C.ACCOUNT_ID,)).fetchone()[0]

    age = (
        japan_time()
        - normalize_time(latest["captured_at"])
    ).total_seconds()

    if (
        not latest["valuation_ready"]
        or latest["ledger_id"] != ledger_id
        or not 0 <= age <= MAX_VALUATION_AGE
    ):

        account["valuation_status"] = "STALE"

        return history

    values = {
        (
            row["symbol"],
            row.get("exchange", 1)
        ): row
        for row in latest["positions"]
    }

    for position in positions:

        key = (
            position["symbol"],
            position["exchange"]
        )

        row = values.get(key)

        if (
            row is None
            or row["quantity"] != position["quantity"]
            or row["acquisition_cost"]
               != position["acquisition_cost"]
        ):

            account["valuation_status"] = "STALE"

            return history

    for position in positions:

        row = values[
            (
                position["symbol"],
                position["exchange"]
            )
        ]

        for field in (
            "current_price",
            "market_value",
            "unrealized_pnl",
            "unrealized_pnl_rate"
        ):

            position[field] = row.get(field)

    for field in (
        "market_equity",
        "market_value",
        "unrealized_pnl"
    ):

        account[field] = latest[field]

    account["valuation_status"] = "CURRENT"

    return history
