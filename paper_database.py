from decimal import Decimal, InvalidOperation

from database import connect_db, now
from paper_config import PaperConfig as C


class PaperAccountError(Exception):
    pass


def to_minor(value):

    if isinstance(value, bool):

        raise PaperAccountError(
            "Invalid money value"
        )

    try:

        amount = Decimal(str(value))

    except (InvalidOperation, ValueError):

        raise PaperAccountError(
            "Invalid money value"
        )

    if not amount.is_finite():

        raise PaperAccountError(
            "Non-finite money value"
        )

    scaled = amount * C.MONEY_SCALE

    if scaled != scaled.to_integral_value():

        raise PaperAccountError(
            "Unsupported money precision"
        )

    if abs(scaled) > 9223372036854775807:

        raise PaperAccountError(
            "Money value out of range"
        )

    return int(scaled)


def from_minor(value):

    return float(
        Decimal(value) / C.MONEY_SCALE
    )


def init_paper_db():

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS paper_accounts (
                id INTEGER PRIMARY KEY,
                currency TEXT NOT NULL,
                mode TEXT NOT NULL
                    CHECK(mode = 'PAPER'),
                initial_capital INTEGER NOT NULL
                    CHECK(initial_capital > 0),
                cash_balance INTEGER NOT NULL
                    CHECK(cash_balance >= 0),
                reserved_cash INTEGER NOT NULL DEFAULT 0
                    CHECK(reserved_cash >= 0),
                realized_pnl INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK(reserved_cash <= cash_balance)
            );

            CREATE TABLE IF NOT EXISTS paper_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                event_key TEXT NOT NULL UNIQUE,
                cash_delta INTEGER NOT NULL,
                balance_after INTEGER NOT NULL
                    CHECK(balance_after >= 0),
                reference_type TEXT,
                reference_id INTEGER,
                created_at TEXT NOT NULL,
                description TEXT,
                FOREIGN KEY(account_id)
                    REFERENCES paper_accounts(id)
            );

            CREATE INDEX IF NOT EXISTS idx_paper_ledger
                ON paper_ledger(account_id, id);
        """)


def initialize_account():

    if C.MODE != "PAPER":

        raise PaperAccountError(
            "PAPER mode required"
        )

    capital = to_minor(C.INITIAL_CAPITAL)

    if capital <= 0:

        raise PaperAccountError(
            "Invalid initial capital"
        )

    init_paper_db()

    with connect_db() as conn:

        conn.execute("BEGIN IMMEDIATE")

        existing = conn.execute("""
            SELECT *
            FROM paper_accounts
            WHERE id = ?
        """, (C.ACCOUNT_ID,)).fetchone()

        if existing is not None:

            return False

        timestamp = now()

        conn.execute("""
            INSERT INTO paper_accounts (
                id,
                currency,
                mode,
                initial_capital,
                cash_balance,
                reserved_cash,
                realized_pnl,
                created_at,
                updated_at
            )
            VALUES (
                ?, ?, 'PAPER', ?, ?,
                0, 0, ?, ?
            )
        """, (
            C.ACCOUNT_ID,
            C.CURRENCY,
            capital,
            capital,
            timestamp,
            timestamp
        ))

        conn.execute("""
            INSERT INTO paper_ledger (
                account_id,
                event_type,
                event_key,
                cash_delta,
                balance_after,
                created_at,
                description
            )
            VALUES (
                ?, 'INITIAL_CAPITAL',
                ?, ?, ?, ?, ?
            )
        """, (
            C.ACCOUNT_ID,
            f"INITIAL:{C.ACCOUNT_ID}",
            capital,
            capital,
            timestamp,
            "Initial virtual capital"
        ))

    return True


def get_account():

    with connect_db() as conn:

        row = conn.execute("""
            SELECT *
            FROM paper_accounts
            WHERE id = ?
        """, (C.ACCOUNT_ID,)).fetchone()

    if row is None:

        raise PaperAccountError(
            "Account not initialized"
        )

    account = dict(row)

    account["available_cash"] = (
        account["cash_balance"]
        - account["reserved_cash"]
    )

    for key in (
        "initial_capital",
        "cash_balance",
        "reserved_cash",
        "available_cash",
        "realized_pnl"
    ):

        account[key] = from_minor(
            account[key]
        )

    return account


def get_ledger(limit=100):

    if type(limit) is not int or not 1 <= limit <= 1000:

        raise PaperAccountError(
            "Invalid ledger limit"
        )

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT *
            FROM paper_ledger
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

        item["cash_delta"] = from_minor(
            item["cash_delta"]
        )

        item["balance_after"] = from_minor(
            item["balance_after"]
        )

        result.append(item)

    return result


def verify_account():

    with connect_db() as conn:

        conn.execute("BEGIN")

        account = conn.execute("""
            SELECT *
            FROM paper_accounts
            WHERE id = ?
        """, (C.ACCOUNT_ID,)).fetchone()

        if account is None:

            raise PaperAccountError(
                "Account not initialized"
            )

        rows = conn.execute("""
            SELECT *
            FROM paper_ledger
            WHERE account_id = ?
            ORDER BY id
        """, (C.ACCOUNT_ID,)).fetchall()

        if not rows:

            raise PaperAccountError(
                "Missing ledger"
            )

        first = rows[0]

        if (
            first["event_type"] != "INITIAL_CAPITAL"
            or first["cash_delta"] != account["initial_capital"]
        ):

            raise PaperAccountError(
                "Invalid initial capital record"
            )

        balance = 0

        for index, row in enumerate(rows):

            if (
                index > 0
                and row["event_type"] == "INITIAL_CAPITAL"
            ):

                raise PaperAccountError(
                    "Duplicate initial capital"
                )

            balance += row["cash_delta"]

            if (
                balance < 0
                or balance != row["balance_after"]
            ):

                raise PaperAccountError(
                    "Ledger balance mismatch"
                )

        if balance != account["cash_balance"]:

            raise PaperAccountError(
                "Account balance mismatch"
            )

        if not (
            0 <= account["reserved_cash"] <= balance
        ):

            raise PaperAccountError(
                "Invalid reserved cash"
            )

        return True
