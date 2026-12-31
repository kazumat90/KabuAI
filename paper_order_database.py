from database import connect_db

from paper_database import init_paper_db
from risk_database import init_risk_db


def init_order_db():

    init_paper_db()
    init_risk_db()

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS paper_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                account_id INTEGER NOT NULL,
                risk_item_id INTEGER NOT NULL,

                client_order_id TEXT NOT NULL UNIQUE,

                symbol TEXT NOT NULL,
                symbol_name TEXT,

                exchange INTEGER NOT NULL DEFAULT 1,

                side TEXT NOT NULL
                    CHECK(side IN ('BUY', 'SELL')),

                order_type TEXT NOT NULL
                    CHECK(order_type IN ('LIMIT', 'MARKET')),

                quantity INTEGER NOT NULL
                    CHECK(quantity > 0),

                filled_quantity INTEGER NOT NULL DEFAULT 0
                    CHECK(filled_quantity >= 0),

                limit_price INTEGER,
                stop_price INTEGER,
                target_price INTEGER,

                reserved_cash INTEGER NOT NULL DEFAULT 0
                    CHECK(reserved_cash >= 0),

                status TEXT NOT NULL
                    CHECK(status IN (
                        'CREATED',
                        'PENDING',
                        'PARTIAL',
                        'FILLED',
                        'REJECTED',
                        'CANCELLED'
                    )),

                mode TEXT NOT NULL
                    CHECK(mode = 'PAPER'),

                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                CHECK(filled_quantity <= quantity),

                CHECK(
                    order_type != 'LIMIT'
                    OR (
                        limit_price IS NOT NULL
                        AND limit_price > 0
                    )
                ),

                UNIQUE(account_id, risk_item_id, side),

                FOREIGN KEY(account_id)
                    REFERENCES paper_accounts(id),

                FOREIGN KEY(risk_item_id)
                    REFERENCES risk_items(id)
            );

            CREATE TABLE IF NOT EXISTS paper_order_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                order_id INTEGER NOT NULL,

                previous_status TEXT,
                new_status TEXT NOT NULL,

                event_type TEXT NOT NULL,
                created_at TEXT NOT NULL,
                description TEXT,

                FOREIGN KEY(order_id)
                    REFERENCES paper_orders(id)
            );

            CREATE INDEX IF NOT EXISTS idx_paper_orders_status
                ON paper_orders(account_id, status);

            CREATE INDEX IF NOT EXISTS idx_paper_order_events
                ON paper_order_events(order_id, id);
        """)
