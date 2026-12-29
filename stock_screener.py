import math
import json

from database import connect_db, get_latest_scan


RANKING_WEIGHTS = {
    1: 15,
    3: 10,
    4: 20,
    5: 5,
    6: 10,
    7: 10
}

MAX_RANK = 50
DEFAULT_LIMIT = 30


def calculate_score(rankings):

    valid = {
        kind: rank
        for kind, rank in rankings.items()
        if kind in RANKING_WEIGHTS
        and isinstance(rank, int)
        and 1 <= rank <= MAX_RANK
    }

    appearance_score = len(valid) * 5

    ranking_score = sum(
        RANKING_WEIGHTS[kind]
        * (MAX_RANK + 1 - rank)
        / MAX_RANK
        for kind, rank in valid.items()
    )

    return round(
        appearance_score + ranking_score,
        2
    )


def screen_stocks(scan_id=None, limit=DEFAULT_LIMIT):

    if not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")

    if scan_id is None:

        latest = get_latest_scan()

        if not latest:
            return []

        scan_id = latest["id"]

    with connect_db() as conn:

        scan = conn.execute("""
            SELECT *
            FROM scan_runs
            WHERE id = ?
        """, (scan_id,)).fetchone()

        if not scan or scan["status"] != "SUCCESS":
            return []

        rows = conn.execute("""
            SELECT
                i.symbol,
                i.symbol_name,
                i.exchange_name,
                i.current_price,
                i.rank,
                s.ranking_type,
                s.fetched_at
            FROM ranking_items AS i
            JOIN ranking_snapshots AS s
                ON i.snapshot_id = s.id
            WHERE s.scan_id = ?
            ORDER BY s.fetched_at, i.id
        """, (scan_id,)).fetchall()

    stocks = {}

    for row in rows:

        symbol = row["symbol"]
        exchange = row["exchange_name"] or ""
        key = (symbol, exchange)

        if key not in stocks:

            stocks[key] = {
                "scan_id": scan_id,
                "symbol": symbol,
                "name": row["symbol_name"],
                "exchange": exchange,
                "current_price": None,
                "rankings": {},
                "appearance_count": 0,
                "score": 0
            }

        stock = stocks[key]

        price = row["current_price"]

        if (
            isinstance(price, (int, float))
            and math.isfinite(price)
            and price > 0
        ):
            stock["current_price"] = price

        kind = row["ranking_type"]
        rank = row["rank"]

        if (
            kind in RANKING_WEIGHTS
            and isinstance(rank, int)
            and 1 <= rank <= MAX_RANK
        ):

            previous = stock["rankings"].get(kind)

            if previous is None or rank < previous:
                stock["rankings"][kind] = rank

    results = []

    for stock in stocks.values():

        if stock["current_price"] is None:
            continue

        if not stock["rankings"]:
            continue

        stock["appearance_count"] = len(
            stock["rankings"]
        )

        stock["score"] = calculate_score(
            stock["rankings"]
        )

        results.append(stock)

    results.sort(
        key=lambda stock: (
            -stock["score"],
            -stock["appearance_count"],
            stock["symbol"],
            stock["exchange"]
        )
    )

    return results[:limit]


if __name__ == "__main__":

    results = screen_stocks()

    print("Screened stocks:", len(results))
    print("-" * 70)

    for index, stock in enumerate(results, 1):

        print(
            f'{index:2d} '
            f'{stock["symbol"]:6s} '
            f'{stock["score"]:6.2f} '
            f'{stock["appearance_count"]}/6 '
            f'{stock["current_price"]:10,.1f} '
            f'{stock["name"] or ""}'
        )
