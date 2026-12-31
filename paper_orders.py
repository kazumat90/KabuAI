import json

from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor


def get_orders(limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:

        raise ValueError(
            "Invalid limit"
        )

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT *
            FROM paper_orders
            WHERE account_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (
            C.ACCOUNT_ID,
            limit
        )).fetchall()

    orders = []

    for row in rows:

        order = dict(row)

        for key in (
            "limit_price",
            "stop_price",
            "target_price",
            "reserved_cash"
        ):

            if order[key] is not None:

                order[key] = from_minor(
                    order[key]
                )

        orders.append(order)

    return orders


if __name__ == "__main__":

    orders = get_orders()

    print(json.dumps({
        "mode": "PAPER",
        "order_count": len(orders),
        "order_allowed": False,
        "orders": orders
    }, ensure_ascii=False, indent=2))
