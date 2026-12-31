from paper_config import PaperConfig as C
from paper_sell_accounting import calculate_sell_accounting


def replay_trades(conn):

    from paper_portfolio_integrity import PortfolioIntegrityError

    def require(condition, message):
        if not condition:
            raise PortfolioIntegrityError(message)

    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }

    trades = []
    expected_ledger_ids = set()
    execution_keys = set()

    specifications = [
        (
            "paper_orders",
            "paper_fills",
            "order_id",
            "BUY_FILL",
            "PAPER_FILL"
        )
    ]

    if "paper_sell_orders" in tables:
        require(
            "paper_sell_fills" in tables,
            "Missing sell fills table"
        )

        specifications.append((
            "paper_sell_orders",
            "paper_sell_fills",
            "sell_order_id",
            "SELL_FILL",
            "PAPER_SELL_FILL"
        ))

    for orders_table, fills_table, fk, event, reference in specifications:

        selling = event == "SELL_FILL"

        orders = conn.execute(
            f"SELECT * FROM {orders_table} WHERE account_id = ?",
            (C.ACCOUNT_ID,)
        ).fetchall()

        for order in orders:

            fills = conn.execute(
                f"SELECT * FROM {fills_table} WHERE {fk} = ?",
                (order["id"],)
            ).fetchall()

            filled = sum(f["quantity"] for f in fills)
            quantity = order["quantity"]
            status = order["status"]

            require(
                filled == order["filled_quantity"],
                "Filled quantity mismatch"
            )

            if status == "FILLED":
                require(filled == quantity, "Invalid FILLED order")

            elif status == "PARTIAL":
                require(0 < filled < quantity, "Invalid PARTIAL order")

            elif status == "CANCELLED":
                require(0 <= filled < quantity, "Invalid cancelled order")

            else:
                require(filled == 0, "Unexpected filled quantity")

            if selling:

                reserved = (
                    quantity - filled
                    if status in ("PENDING", "PARTIAL")
                    else 0
                )

                require(
                    order["reserved_quantity"] == reserved,
                    "Invalid sell reservation"
                )

            elif fills:

                require(
                    order["side"] == "BUY"
                    and order["order_type"] == "LIMIT",
                    "Unsupported buy order"
                )

            for fill in fills:

                key = fill["execution_key"]

                require(
                    key not in execution_keys,
                    "Duplicate execution key"
                )

                execution_keys.add(key)

                gross = fill["price"] * fill["quantity"]

                require(
                    gross == fill["gross_amount"],
                    "Gross amount mismatch"
                )

                if order["order_type"] == "LIMIT":

                    valid = (
                        fill["price"] >= order["limit_price"]
                        if selling
                        else fill["price"] <= order["limit_price"]
                    )

                    require(valid, "Limit price violation")

                delta = (
                    gross - fill["fee"]
                    if selling
                    else -(gross + fill["fee"])
                )

                require(
                    fill["cash_delta"] == delta,
                    "Fill cash delta mismatch"
                )

                ledger = conn.execute("""
                    SELECT *
                    FROM paper_ledger
                    WHERE account_id = ?
                      AND event_type = ?
                      AND reference_type = ?
                      AND reference_id = ?
                """, (
                    C.ACCOUNT_ID,
                    event,
                    reference,
                    fill["id"]
                )).fetchall()

                require(
                    len(ledger) == 1,
                    "Missing or duplicate fill ledger"
                )

                require(
                    ledger[0]["cash_delta"] == delta,
                    "Ledger amount mismatch"
                )

                expected_ledger_ids.add(ledger[0]["id"])

                trades.append((
                    ledger[0]["id"],
                    selling,
                    order,
                    fill
                ))

    actual_ledger_ids = {
        row["id"]
        for row in conn.execute("""
            SELECT id
            FROM paper_ledger
            WHERE account_id = ?
              AND (
                  event_type IN ('BUY_FILL', 'SELL_FILL')
                  OR reference_type IN (
                      'PAPER_FILL', 'PAPER_SELL_FILL'
                  )
              )
        """, (C.ACCOUNT_ID,))
    }

    require(
        actual_ledger_ids == expected_ledger_ids,
        "Unmatched fill ledger"
    )

    expected = {}

    for _, selling, order, fill in sorted(
        trades, key=lambda item: item[0]
    ):

        key = (order["symbol"], order["exchange"])

        position = expected.setdefault(key, {
            "quantity": 0,
            "acquisition_cost": 0,
            "realized_pnl": 0
        })

        if not selling:

            position["quantity"] += fill["quantity"]

            position["acquisition_cost"] += (
                fill["gross_amount"] + fill["fee"]
            )

        else:

            result = calculate_sell_accounting(
                position["quantity"],
                position["acquisition_cost"],
                fill["quantity"],
                fill["price"],
                fill["fee"]
            )

            require(
                result["allocated_cost"]
                == fill["acquisition_cost"],
                "Sell acquisition cost mismatch"
            )

            require(
                result["realized_pnl"]
                == fill["realized_pnl"],
                "Realized PnL mismatch"
            )

            position["quantity"] = result["remaining_quantity"]
            position["acquisition_cost"] = result["remaining_cost"]
            position["realized_pnl"] += result["realized_pnl"]

    actual = {}

    for row in conn.execute("""
        SELECT *
        FROM paper_positions
        WHERE account_id = ?
    """, (C.ACCOUNT_ID,)):

        key = (row["symbol"], row["exchange"])

        actual[key] = {
            "quantity": row["quantity"],
            "acquisition_cost": row["acquisition_cost"],
            "realized_pnl": row["realized_pnl"]
        }

    require(actual == expected, "Position balance mismatch")

    if "paper_sell_orders" in tables:

        for row in conn.execute("""
            SELECT symbol, exchange,
                   SUM(reserved_quantity) AS reserved
            FROM paper_sell_orders
            WHERE account_id = ?
            GROUP BY symbol, exchange
        """, (C.ACCOUNT_ID,)):

            key = (row["symbol"], row["exchange"])

            require(
                key in actual
                and 0 <= row["reserved"] <= actual[key]["quantity"],
                "Sell reservation exceeds position"
            )

    account = conn.execute("""
        SELECT realized_pnl
        FROM paper_accounts
        WHERE id = ?
    """, (C.ACCOUNT_ID,)).fetchone()

    require(
        account["realized_pnl"] == sum(
            p["realized_pnl"] for p in expected.values()
        ),
        "Account realized PnL mismatch"
    )

    return True
