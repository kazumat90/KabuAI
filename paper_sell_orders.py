import json

from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor

from paper_sell_manager import (
    verify_sell_state
)

from paper_order_execution import require_paper


def get_sell_orders(limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid sell order limit")

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT *
            FROM paper_sell_orders
            WHERE account_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (
            C.ACCOUNT_ID,
            limit
        )).fetchall()

    result = []

    for row in rows:

        item = dict(row)

        if item["limit_price"] is not None:

            item["limit_price"] = from_minor(
                item["limit_price"]
            )

        result.append(item)

    return result


def get_sellable_positions():

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT
                p.*,
                COALESCE(SUM(o.reserved_quantity), 0)
                    AS reserved_quantity
            FROM paper_positions AS p
            LEFT JOIN paper_sell_orders AS o
                ON o.account_id = p.account_id
                AND o.symbol = p.symbol
                AND o.exchange = p.exchange
                AND o.status IN ('PENDING', 'PARTIAL')
            WHERE p.account_id = ?
              AND p.quantity > 0
            GROUP BY
                p.account_id,
                p.symbol,
                p.exchange
            ORDER BY p.symbol
        """, (C.ACCOUNT_ID,)).fetchall()

    result = []

    for row in rows:

        item = dict(row)

        item["available_quantity"] = (
            item["quantity"]
            - item["reserved_quantity"]
        )

        item["acquisition_cost"] = from_minor(
            item["acquisition_cost"]
        )

        item["realized_pnl"] = from_minor(
            item["realized_pnl"]
        )

        result.append(item)

    return result


def check_sell_integrity():

    require_paper()

    with connect_db() as conn:

        conn.execute("BEGIN")

        return verify_sell_state(conn)


if __name__ == "__main__":

    check_sell_integrity()

    print(json.dumps({
        "mode": "PAPER",
        "integrity": "PASS",
        "sellable_positions": get_sellable_positions(),
        "sell_orders": get_sell_orders(),
        "order_allowed": False
    }, ensure_ascii=False, indent=2))

    print("PAPER SELL ORDER CHECK PASSED")
