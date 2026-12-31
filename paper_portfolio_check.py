import json

from database import connect_db
from paper_config import PaperConfig as C
from paper_database import get_account, from_minor
from paper_orders import get_orders

from paper_portfolio import (
    get_fills,
    get_positions
)

from paper_portfolio_integrity import (
    check_portfolio_integrity
)


if __name__ == "__main__":

    check_portfolio_integrity()

    account = get_account()
    positions = get_positions()
    fills = get_fills()

    with connect_db() as conn:

        cost = conn.execute("""
            SELECT COALESCE(
                SUM(acquisition_cost), 0
            )
            FROM paper_positions
            WHERE account_id = ?
        """, (C.ACCOUNT_ID,)).fetchone()[0]

    print(json.dumps({
        "mode": "PAPER",
        "integrity": "PASS",
        "account": account,
        "position_count": len(positions),
        "acquisition_cost": from_minor(cost),
        "book_value_equity": (
            account["cash_balance"]
            + from_minor(cost)
        ),
        "market_value_equity": None,
        "unrealized_pnl": None,
        "positions": positions,
        "recent_fills": fills,
        "orders": get_orders(),
        "order_allowed": False
    }, ensure_ascii=False, indent=2))

    print("PAPER PORTFOLIO CHECK PASSED")
