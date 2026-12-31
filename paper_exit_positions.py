from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor


def get_exit_positions():

    with connect_db() as conn:

        positions = conn.execute("""
            SELECT *
            FROM paper_positions
            WHERE account_id = ?
              AND quantity > 0
        """, (C.ACCOUNT_ID,)).fetchall()

        results = []

        for position in positions:

            row = conn.execute("""
                SELECT
                    MIN(stop_price) AS stop_price,
                    MIN(target_price) AS target_price
                FROM paper_orders
                WHERE account_id = ?
                  AND symbol = ?
                  AND exchange = ?
                  AND side = 'BUY'
                  AND filled_quantity > 0
            """, (
                C.ACCOUNT_ID,
                position["symbol"],
                position["exchange"]
            )).fetchone()

            if (
                row["stop_price"] is None
                or row["target_price"] is None
            ):
                raise RuntimeError(
                    "Missing exit prices"
                )

            result = dict(position)

            result["stop_price"] = from_minor(
                row["stop_price"]
            )

            result["target_price"] = from_minor(
                row["target_price"]
            )

            results.append(result)

        return results
