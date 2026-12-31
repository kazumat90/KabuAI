from database import connect_db
from paper_order_database import init_order_db


def init_fill_db():

    init_order_db()

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS paper_fills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                order_id INTEGER NOT NULL,

                execution_key TEXT NOT NULL UNIQUE,

                quantity INTEGER NOT NULL
                    CHECK(
                        typeof(quantity) = 'integer'
                        AND quantity > 0
                    ),

                price INTEGER NOT NULL
                    CHECK(
                        typeof(price) = 'integer'
                        AND price > 0
                    ),

                gross_amount INTEGER NOT NULL
                    CHECK(
                        typeof(gross_amount) = 'integer'
                        AND gross_amount > 0
                    ),

                fee INTEGER NOT NULL DEFAULT 0
                    CHECK(
                        typeof(fee) = 'integer'
                        AND fee >= 0
                    ),

                cash_delta INTEGER NOT NULL
                    CHECK(typeof(cash_delta) = 'integer'),

                quote_time TEXT NOT NULL,

                executed_at TEXT NOT NULL,

                source TEXT NOT NULL
                    CHECK(source IN (
                        'SYNTHETIC',
                        'PAPER_BOARD'
                    )),

                quote_json TEXT NOT NULL,

                CHECK(gross_amount = price * quantity),

                FOREIGN KEY(order_id)
                    REFERENCES paper_orders(id)
            );

            CREATE TABLE IF NOT EXISTS paper_positions (
                account_id INTEGER NOT NULL,

                symbol TEXT NOT NULL,
                symbol_name TEXT,

                exchange INTEGER NOT NULL,

                quantity INTEGER NOT NULL
                    CHECK(
                        typeof(quantity) = 'integer'
                        AND quantity >= 0
                    ),

                acquisition_cost INTEGER NOT NULL
                    CHECK(
                        typeof(acquisition_cost) = 'integer'
                        AND acquisition_cost >= 0
                    ),

                realized_pnl INTEGER NOT NULL DEFAULT 0
                    CHECK(typeof(realized_pnl) = 'integer'),

                opened_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                CHECK(
                    (quantity = 0 AND acquisition_cost = 0)
                    OR
                    (quantity > 0 AND acquisition_cost > 0)
                ),

                PRIMARY KEY(
                    account_id,
                    symbol,
                    exchange
                ),

                FOREIGN KEY(account_id)
                    REFERENCES paper_accounts(id)
            );

            CREATE INDEX IF NOT EXISTS idx_paper_fills_order
                ON paper_fills(order_id, id);

            CREATE INDEX IF NOT EXISTS idx_paper_fills_time
                ON paper_fills(executed_at);

            CREATE INDEX IF NOT EXISTS idx_paper_positions
                ON paper_positions(account_id, quantity);
        """)
