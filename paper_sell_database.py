from database import connect_db
from paper_fill_database import init_fill_db


def init_sell_db():

    init_fill_db()

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS paper_sell_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                account_id INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                exchange INTEGER NOT NULL,

                client_order_id TEXT NOT NULL UNIQUE,

                quantity INTEGER NOT NULL
                    CHECK(
                        typeof(quantity) = 'integer'
                        AND quantity > 0
                    ),

                filled_quantity INTEGER NOT NULL DEFAULT 0
                    CHECK(
                        typeof(filled_quantity) = 'integer'
                        AND filled_quantity >= 0
                    ),

                reserved_quantity INTEGER NOT NULL DEFAULT 0
                    CHECK(
                        typeof(reserved_quantity) = 'integer'
                        AND reserved_quantity >= 0
                    ),

                order_type TEXT NOT NULL
                    CHECK(order_type IN ('LIMIT', 'MARKET')),

                limit_price INTEGER,

                reason TEXT NOT NULL
                    CHECK(reason IN (
                        'MANUAL',
                        'STOP_LOSS',
                        'TAKE_PROFIT',
                        'END_OF_DAY'
                    )),

                status TEXT NOT NULL
                    CHECK(status IN (
                        'CREATED',
                        'PENDING',
                        'PARTIAL',
                        'FILLED',
                        'CANCELLED',
                        'REJECTED'
                    )),

                mode TEXT NOT NULL DEFAULT 'PAPER'
                    CHECK(mode = 'PAPER'),

                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                CHECK(filled_quantity <= quantity),

                CHECK(
                    reserved_quantity
                    <= quantity - filled_quantity
                ),

                CHECK(
                    (
                        order_type = 'LIMIT'
                        AND limit_price IS NOT NULL
                        AND typeof(limit_price) = 'integer'
                        AND limit_price > 0
                    )
                    OR
                    (
                        order_type = 'MARKET'
                        AND limit_price IS NULL
                    )
                ),

                CHECK(
                    (
                        status = 'PENDING'
                        AND filled_quantity = 0
                        AND reserved_quantity = quantity
                    )
                    OR
                    (
                        status = 'PARTIAL'
                        AND filled_quantity > 0
                        AND filled_quantity < quantity
                        AND reserved_quantity =
                            quantity - filled_quantity
                    )
                    OR
                    (
                        status = 'FILLED'
                        AND filled_quantity = quantity
                        AND reserved_quantity = 0
                    )
                    OR
                    (
                        status IN ('CREATED', 'REJECTED')
                        AND filled_quantity = 0
                        AND reserved_quantity = 0
                    )
                    OR
                    (
                        status = 'CANCELLED'
                        AND filled_quantity < quantity
                        AND reserved_quantity = 0
                    )
                ),

                FOREIGN KEY(
                    account_id,
                    symbol,
                    exchange
                )
                REFERENCES paper_positions(
                    account_id,
                    symbol,
                    exchange
                )
            );

            CREATE TABLE IF NOT EXISTS paper_sell_fills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                sell_order_id INTEGER NOT NULL,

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

                acquisition_cost INTEGER NOT NULL
                    CHECK(
                        typeof(acquisition_cost) = 'integer'
                        AND acquisition_cost > 0
                    ),

                cash_delta INTEGER NOT NULL
                    CHECK(
                        typeof(cash_delta) = 'integer'
                        AND cash_delta >= 0
                    ),

                realized_pnl INTEGER NOT NULL
                    CHECK(typeof(realized_pnl) = 'integer'),

                quote_time TEXT NOT NULL,
                executed_at TEXT NOT NULL,

                source TEXT NOT NULL
                    CHECK(source IN (
                        'SYNTHETIC',
                        'PAPER_BOARD'
                    )),

                quote_json TEXT NOT NULL,

                CHECK(gross_amount = price * quantity),

                CHECK(cash_delta = gross_amount - fee),

                CHECK(
                    realized_pnl =
                        cash_delta - acquisition_cost
                ),

                FOREIGN KEY(sell_order_id)
                    REFERENCES paper_sell_orders(id)
            );

            CREATE TABLE IF NOT EXISTS paper_sell_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                sell_order_id INTEGER NOT NULL,

                previous_status TEXT,
                new_status TEXT NOT NULL,

                event_type TEXT NOT NULL,
                created_at TEXT NOT NULL,
                description TEXT,

                FOREIGN KEY(sell_order_id)
                    REFERENCES paper_sell_orders(id)
            );

            CREATE INDEX IF NOT EXISTS idx_sell_orders_position
                ON paper_sell_orders(
                    account_id,
                    symbol,
                    exchange,
                    status
                );

            CREATE INDEX IF NOT EXISTS idx_sell_fills_order
                ON paper_sell_fills(sell_order_id, id);

            CREATE INDEX IF NOT EXISTS idx_sell_events_order
                ON paper_sell_events(sell_order_id, id);
        """)
