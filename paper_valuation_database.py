import json

from database import connect_db, now
from paper_config import PaperConfig as C
from paper_database import to_minor, from_minor
from paper_risk_snapshot import build_account_snapshot


def init_valuation_db():

    with connect_db() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS
            paper_valuation_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                captured_at TEXT NOT NULL,
                ledger_id INTEGER NOT NULL,
                cash_balance INTEGER NOT NULL,
                acquisition_cost INTEGER NOT NULL,
                market_value INTEGER,
                market_equity INTEGER,
                unrealized_pnl INTEGER,
                realized_pnl INTEGER NOT NULL,
                valuation_ready INTEGER NOT NULL
                    CHECK (valuation_ready IN (0, 1)),
                positions_json TEXT NOT NULL,
                FOREIGN KEY (account_id)
                    REFERENCES paper_accounts(id)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_paper_valuation_account
            ON paper_valuation_snapshots(
                account_id, id DESC
            )
        """)


def save_valuation(valuations):

    init_valuation_db()

    with connect_db() as conn:

        conn.execute("BEGIN IMMEDIATE")

        account = build_account_snapshot(conn)

        positions = conn.execute("""
            SELECT symbol, exchange, quantity,
                   acquisition_cost
            FROM paper_positions
            WHERE account_id = ?
              AND quantity > 0
        """, (C.ACCOUNT_ID,)).fetchall()

        expected = {
            (row["symbol"], row["exchange"]): row
            for row in positions
        }

        actual = {}

        for row in valuations:

            key = (
                row["symbol"],
                row.get("exchange", 1)
            )

            if key in actual:
                raise ValueError("Duplicate valuation")

            actual[key] = row

        ready = (
            set(expected) == set(actual)
            and all(
                row.get("valuation_ready") is True
                for row in actual.values()
            )
        )

        market = None
        unrealized = None
        equity = None

        cash = to_minor(account["cash_balance"])
        cost = to_minor(account["acquisition_cost"])
        realized = to_minor(account["realized_pnl"])

        if ready:

            market = 0

            for key, position in expected.items():

                row = actual[key]

                if (
                    row["quantity"] != position["quantity"]
                    or to_minor(row["acquisition_cost"])
                       != position["acquisition_cost"]
                ):
                    raise ValueError(
                        "Position valuation mismatch"
                    )

                price = to_minor(row["current_price"])

                if price <= 0:
                    raise ValueError("Invalid price")

                value = price * position["quantity"]

                if value != to_minor(row["market_value"]):
                    raise ValueError("Invalid market value")

                market += value

            unrealized = market - cost
            equity = cash + market

        ledger_id = conn.execute("""
            SELECT COALESCE(MAX(id), 0)
            FROM paper_ledger
            WHERE account_id = ?
        """, (C.ACCOUNT_ID,)).fetchone()[0]

        cursor = conn.execute("""
            INSERT INTO paper_valuation_snapshots (
                account_id,
                captured_at,
                ledger_id,
                cash_balance,
                acquisition_cost,
                market_value,
                market_equity,
                unrealized_pnl,
                realized_pnl,
                valuation_ready,
                positions_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            C.ACCOUNT_ID,
            now(),
            ledger_id,
            cash,
            cost,
            market,
            equity,
            unrealized,
            realized,
            int(ready),
            json.dumps(
                valuations,
                ensure_ascii=False,
                allow_nan=False
            )
        ))

        return cursor.lastrowid


def decode_snapshot(row):

    result = dict(row)

    for field in (
        "cash_balance",
        "acquisition_cost",
        "market_value",
        "market_equity",
        "unrealized_pnl",
        "realized_pnl"
    ):

        if result[field] is not None:

            result[field] = from_minor(
                result[field]
            )

    result["valuation_ready"] = bool(
        result["valuation_ready"]
    )

    result["positions"] = json.loads(
        result.pop("positions_json")
    )

    return result


def load_valuation_history(conn, limit=500):

    exists = conn.execute("""
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table'
          AND name = 'paper_valuation_snapshots'
    """).fetchone()

    if exists is None:
        return []

    return [
        decode_snapshot(row)
        for row in conn.execute("""
            SELECT *
            FROM paper_valuation_snapshots
            WHERE account_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (C.ACCOUNT_ID, limit))
    ]
