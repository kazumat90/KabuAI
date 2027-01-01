from paper_dashboard_valuation import attach_valuation
from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor
from paper_risk_snapshot import build_account_snapshot


def convert_money(row, fields):

    result = dict(row)

    for field in fields:

        if result.get(field) is not None:

            result[field] = from_minor(
                result[field]
            )

    return result


def get_paper_dashboard():

    with connect_db() as conn:

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        account = build_account_snapshot(conn)

        positions = [
            convert_money(
                row,
                ["acquisition_cost", "realized_pnl"]
            )
            for row in conn.execute("""
                SELECT *
                FROM paper_positions
                WHERE account_id = ?
                  AND quantity > 0
                ORDER BY symbol
            """, (C.ACCOUNT_ID,))
        ]

        for position in positions:

            position["average_price"] = (
                position["acquisition_cost"]
                / position["quantity"]
            )

        buys = [
            convert_money(
                row,
                [
                    "limit_price",
                    "stop_price",
                    "target_price",
                    "reserved_cash"
                ]
            )
            for row in conn.execute("""
                SELECT *
                FROM paper_orders
                WHERE account_id = ?
                ORDER BY id DESC
                LIMIT 100
            """, (C.ACCOUNT_ID,))
        ]

        sells = [
            convert_money(row, ["limit_price"])
            for row in conn.execute("""
                SELECT *
                FROM paper_sell_orders
                WHERE account_id = ?
                ORDER BY id DESC
                LIMIT 100
            """, (C.ACCOUNT_ID,))
        ]

        fills = [
            convert_money(
                row,
                ["price", "gross_amount", "realized_pnl"]
            )
            for row in conn.execute("""
                SELECT
                    f.id,
                    o.symbol,
                    'BUY' AS side,
                    f.quantity,
                    f.price,
                    f.gross_amount,
                    NULL AS realized_pnl,
                    f.executed_at,
                    f.source
                FROM paper_fills f
                JOIN paper_orders o
                    ON o.id = f.order_id
                WHERE o.account_id = ?

                UNION ALL

                SELECT
                    f.id,
                    o.symbol,
                    'SELL' AS side,
                    f.quantity,
                    f.price,
                    f.gross_amount,
                    f.realized_pnl,
                    f.executed_at,
                    f.source
                FROM paper_sell_fills f
                JOIN paper_sell_orders o
                    ON o.id = f.sell_order_id
                WHERE o.account_id = ?

                ORDER BY executed_at DESC
                LIMIT 100
            """, (
                C.ACCOUNT_ID,
                C.ACCOUNT_ID
            ))
        ]

        ledger = [
            convert_money(
                row,
                ["cash_delta", "balance_after"]
            )
            for row in conn.execute("""
                SELECT
                    id,
                    event_type,
                    cash_delta,
                    balance_after,
                    created_at
                FROM paper_ledger
                WHERE account_id = ?
                ORDER BY id DESC
                LIMIT 200
            """, (C.ACCOUNT_ID,))
        ]

        valuation_history = attach_valuation(
            conn, account, positions
        )

        return {
            "success": True,
            "valuation_history": valuation_history,
            "mode": "PAPER",
            "account": account,
            "positions": positions,
            "buy_orders": buys,
            "sell_orders": sells,
            "fills": fills,
            "ledger": ledger,
            "order_allowed": False
        }
