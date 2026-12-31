from database import connect_db
from paper_config import PaperConfig as C

from paper_order_execution import (
    require_paper,
    verify_cash_ledger,
    verify_reservations
)


class PortfolioIntegrityError(Exception):
    pass


def verify_portfolio(conn):

    verify_cash_ledger(conn)
    verify_reservations(conn)

    orders = conn.execute("""
        SELECT *
        FROM paper_orders
        WHERE account_id = ?
    """, (C.ACCOUNT_ID,)).fetchall()

    positions = conn.execute("""
        SELECT *
        FROM paper_positions
        WHERE account_id = ?
    """, (C.ACCOUNT_ID,)).fetchall()

    expected = {}
    expected_ledger_ids = set()

    for order in orders:

        fills = conn.execute("""
            SELECT *
            FROM paper_fills
            WHERE order_id = ?
            ORDER BY id
        """, (order["id"],)).fetchall()

        filled_quantity = sum(
            fill["quantity"]
            for fill in fills
        )

        if filled_quantity != order["filled_quantity"]:

            raise PortfolioIntegrityError(
                "Filled quantity mismatch"
            )

        status = order["status"]
        quantity = order["quantity"]

        if status == "FILLED":

            if filled_quantity != quantity:

                raise PortfolioIntegrityError(
                    "Incomplete FILLED order"
                )

        elif status == "PARTIAL":

            if not 0 < filled_quantity < quantity:

                raise PortfolioIntegrityError(
                    "Invalid PARTIAL order"
                )

        elif status == "CANCELLED":

            if not 0 <= filled_quantity < quantity:

                raise PortfolioIntegrityError(
                    "Invalid cancelled order"
                )

        elif filled_quantity != 0:

            raise PortfolioIntegrityError(
                "Unexpected filled quantity"
            )

        if not fills:

            continue

        if (
            order["side"] != "BUY"
            or order["order_type"] != "LIMIT"
        ):

            raise PortfolioIntegrityError(
                "Unsupported filled order"
            )

        key = (
            order["symbol"],
            order["exchange"]
        )

        position = expected.setdefault(
            key,
            {
                "quantity": 0,
                "acquisition_cost": 0
            }
        )

        for fill in fills:

            if fill["price"] > order["limit_price"]:

                raise PortfolioIntegrityError(
                    "Fill exceeds limit price"
                )

            gross = (
                fill["price"] * fill["quantity"]
            )

            if gross != fill["gross_amount"]:

                raise PortfolioIntegrityError(
                    "Gross amount mismatch"
                )

            cost = gross + fill["fee"]

            if fill["cash_delta"] != -cost:

                raise PortfolioIntegrityError(
                    "Fill cash delta mismatch"
                )

            ledger = conn.execute("""
                SELECT *
                FROM paper_ledger
                WHERE account_id = ?
                  AND event_type = 'BUY_FILL'
                  AND reference_type = 'PAPER_FILL'
                  AND reference_id = ?
            """, (
                C.ACCOUNT_ID,
                fill["id"]
            )).fetchall()

            if len(ledger) != 1:

                raise PortfolioIntegrityError(
                    "Missing or duplicate fill ledger"
                )

            if ledger[0]["cash_delta"] != -cost:

                raise PortfolioIntegrityError(
                    "Fill ledger amount mismatch"
                )

            expected_ledger_ids.add(
                ledger[0]["id"]
            )

            position["quantity"] += (
                fill["quantity"]
            )

            position["acquisition_cost"] += cost

    ledger_ids = {
        row["id"]
        for row in conn.execute("""
            SELECT id
            FROM paper_ledger
            WHERE account_id = ?
              AND (
                  event_type = 'BUY_FILL'
                  OR reference_type = 'PAPER_FILL'
              )
        """, (C.ACCOUNT_ID,))
    }

    if ledger_ids != expected_ledger_ids:

        raise PortfolioIntegrityError(
            "Unmatched fill ledger"
        )

    actual = {}

    for row in positions:

        if row["realized_pnl"] != 0:

            raise PortfolioIntegrityError(
                "Sell accounting not supported"
            )

        if row["quantity"] == 0:

            continue

        key = (
            row["symbol"],
            row["exchange"]
        )

        actual[key] = {
            "quantity": row["quantity"],
            "acquisition_cost": row["acquisition_cost"]
        }

    if actual != expected:

        raise PortfolioIntegrityError(
            "Position balance mismatch"
        )

    account = conn.execute("""
        SELECT realized_pnl
        FROM paper_accounts
        WHERE id = ?
    """, (C.ACCOUNT_ID,)).fetchone()

    if account["realized_pnl"] != 0:

        raise PortfolioIntegrityError(
            "Unexpected realized profit or loss"
        )

    return True


def check_portfolio_integrity():

    require_paper()

    with connect_db() as conn:

        conn.execute("BEGIN")

        return verify_portfolio(conn)
