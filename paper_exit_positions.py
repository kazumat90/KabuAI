from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor


def replay_exit_prices(events, expected_quantity):

    quantity = 0
    stops = []
    targets = []

    for event in events:

        filled = event["quantity"]

        if type(filled) is not int or filled <= 0:
            raise RuntimeError("Invalid fill quantity")

        if event["side"] == "BUY":

            stop = event["stop_price"]
            target = event["target_price"]

            if (
                type(stop) is not int
                or type(target) is not int
                or not 0 < stop < target
            ):
                raise RuntimeError("Invalid exit prices")

            quantity += filled

            stops.append(stop)
            targets.append(target)

        elif event["side"] == "SELL":

            quantity -= filled

            if quantity < 0:
                raise RuntimeError("Negative position")

            if quantity == 0:

                stops.clear()
                targets.clear()

        else:

            raise RuntimeError("Invalid fill side")

    if quantity != expected_quantity:

        raise RuntimeError(
            "Position quantity mismatch"
        )

    if quantity == 0:
        return None

    if not stops or not targets:

        raise RuntimeError(
            "Missing exit prices"
        )

    stop = max(stops)
    target = min(targets)

    if stop >= target:

        raise RuntimeError(
            "Conflicting exit prices"
        )

    return {
        "stop_price": stop,
        "target_price": target
    }


def get_exit_positions():

    with connect_db() as conn:

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        positions = conn.execute("""
            SELECT *
            FROM paper_positions
            WHERE account_id = ?
              AND quantity > 0
        """, (C.ACCOUNT_ID,)).fetchall()

        results = []

        for position in positions:

            params = (
                C.ACCOUNT_ID,
                position["symbol"],
                position["exchange"]
            )

            events = conn.execute("""
                SELECT
                    l.id AS ledger_id,
                    'BUY' AS side,
                    f.quantity,
                    o.stop_price,
                    o.target_price
                FROM paper_fills f
                JOIN paper_orders o
                    ON o.id = f.order_id
                JOIN paper_ledger l
                    ON l.reference_type = 'PAPER_FILL'
                    AND l.reference_id = f.id
                    AND l.account_id = o.account_id
                    AND l.event_type = 'BUY_FILL'
                WHERE o.account_id = ?
                  AND o.symbol = ?
                  AND o.exchange = ?

                UNION ALL

                SELECT
                    l.id AS ledger_id,
                    'SELL' AS side,
                    f.quantity,
                    NULL AS stop_price,
                    NULL AS target_price
                FROM paper_sell_fills f
                JOIN paper_sell_orders o
                    ON o.id = f.sell_order_id
                JOIN paper_ledger l
                    ON l.reference_type = 'PAPER_SELL_FILL'
                    AND l.reference_id = f.id
                    AND l.account_id = o.account_id
                    AND l.event_type = 'SELL_FILL'
                WHERE o.account_id = ?
                  AND o.symbol = ?
                  AND o.exchange = ?

                ORDER BY ledger_id
            """, params + params).fetchall()

            prices = replay_exit_prices(
                events,
                position["quantity"]
            )

            result = dict(position)

            result["stop_price"] = from_minor(
                prices["stop_price"]
            )

            result["target_price"] = from_minor(
                prices["target_price"]
            )

            results.append(result)

        return results
