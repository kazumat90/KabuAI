from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor


def get_session_summary():

    with connect_db() as conn:

        account = conn.execute("""
            SELECT *
            FROM paper_accounts
            WHERE id = ?
        """, (C.ACCOUNT_ID,)).fetchone()

        positions = [
            {
                "symbol": row["symbol"],
                "quantity": row["quantity"],
                "acquisition_cost": from_minor(
                    row["acquisition_cost"]
                )
            }
            for row in conn.execute("""
                SELECT *
                FROM paper_positions
                WHERE account_id = ?
                  AND quantity > 0
            """, (C.ACCOUNT_ID,))
        ]

        pending = conn.execute("""
            SELECT COUNT(*)
            FROM paper_orders
            WHERE account_id = ?
              AND status IN (
                  'CREATED', 'PENDING', 'PARTIAL'
              )
        """, (C.ACCOUNT_ID,)).fetchone()[0]

        pending_sells = conn.execute("""
            SELECT COUNT(*)
            FROM paper_sell_orders
            WHERE account_id = ?
              AND status IN (
                  'CREATED', 'PENDING', 'PARTIAL'
              )
        """, (C.ACCOUNT_ID,)).fetchone()[0]

        return {
            "mode": "PAPER",
            "status": (
                "FLAT"
                if not positions
                and pending == 0
                and pending_sells == 0
                else "UNSETTLED"
            ),
            "cash_balance": from_minor(
                account["cash_balance"]
            ),
            "realized_pnl": from_minor(
                account["realized_pnl"]
            ),
            "reserved_cash": from_minor(
                account["reserved_cash"]
            ),
            "pending_buys": pending,
            "pending_sells": pending_sells,
            "remaining_positions": positions,
            "order_allowed": False
        }
