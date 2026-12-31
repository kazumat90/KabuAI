import json

from decimal import Decimal

from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor


def get_fills(limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:

        raise ValueError("Invalid fill limit")

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT
                f.*,
                o.symbol,
                o.symbol_name,
                o.exchange,
                o.side,
                o.account_id
            FROM paper_fills AS f
            JOIN paper_orders AS o
                ON o.id = f.order_id
            WHERE o.account_id = ?
            ORDER BY f.id DESC
            LIMIT ?
        """, (
            C.ACCOUNT_ID,
            limit
        )).fetchall()

    fills = []

    for row in rows:

        item = dict(row)

        for key in (
            "price",
            "gross_amount",
            "fee",
            "cash_delta"
        ):

            item[key] = from_minor(
                item[key]
            )

        item["quote"] = json.loads(
            item.pop("quote_json")
        )

        fills.append(item)

    return fills


def get_positions(include_closed=False):

    if type(include_closed) is not bool:

        raise ValueError("Invalid position option")

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT *
            FROM paper_positions
            WHERE account_id = ?
              AND (? = 1 OR quantity > 0)
            ORDER BY symbol, exchange
        """, (
            C.ACCOUNT_ID,
            int(include_closed)
        )).fetchall()

    positions = []

    for row in rows:

        item = dict(row)

        quantity = item["quantity"]
        cost = item["acquisition_cost"]

        item["average_price"] = (
            float(
                Decimal(cost)
                / C.MONEY_SCALE
                / quantity
            )
            if quantity > 0
            else None
        )

        item["acquisition_cost"] = from_minor(
            cost
        )

        item["realized_pnl"] = from_minor(
            item["realized_pnl"]
        )

        positions.append(item)

    return positions
