import json

from database import connect_db, now


def init_stock_db():

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS stock_master (
                symbol TEXT NOT NULL,
                exchange INTEGER NOT NULL,
                symbol_name TEXT,
                exchange_name TEXT,
                trading_unit REAL,
                industry_code TEXT,
                updated_at TEXT NOT NULL,
                raw_json TEXT NOT NULL,
                PRIMARY KEY (symbol, exchange)
            );

            CREATE TABLE IF NOT EXISTS stock_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_id INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                exchange INTEGER NOT NULL,
                fetched_at TEXT NOT NULL,
                price_time TEXT,
                security_type INTEGER,
                current_price REAL,
                previous_close REAL,
                opening_price REAL,
                high_price REAL,
                low_price REAL,
                trading_volume REAL,
                trading_value REAL,
                vwap REAL,
                buy_price REAL,
                sell_price REAL,
                ranking_score REAL,
                raw_json TEXT NOT NULL,
                metrics_json TEXT NOT NULL,
                FOREIGN KEY (scan_id)
                    REFERENCES scan_runs(id)
            );

            CREATE INDEX IF NOT EXISTS idx_stock_scan
                ON stock_snapshots(scan_id);

            CREATE INDEX IF NOT EXISTS idx_stock_history
                ON stock_snapshots(
                    symbol, exchange, fetched_at
                );
        """)


def save_stock(scan_id, info, board, score, metrics):

    fetched_at = now()

    with connect_db() as conn:

        conn.execute("""
            INSERT INTO stock_master (
                symbol, exchange, symbol_name,
                exchange_name, trading_unit,
                industry_code, updated_at, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT(symbol, exchange) DO UPDATE SET
                symbol_name = excluded.symbol_name,
                exchange_name = excluded.exchange_name,
                trading_unit = excluded.trading_unit,
                industry_code = excluded.industry_code,
                updated_at = excluded.updated_at,
                raw_json = excluded.raw_json
        """, (
            info["Symbol"],
            info["Exchange"],
            info.get("SymbolName"),
            info.get("ExchangeName"),
            info.get("TradingUnit"),
            str(info.get("BisCategory") or "").strip(),
            fetched_at,
            json.dumps(info, ensure_ascii=False)
        ))

        conn.execute("""
            INSERT INTO stock_snapshots (
                scan_id, symbol, exchange,
                fetched_at, price_time, security_type,
                current_price, previous_close,
                opening_price, high_price, low_price,
                trading_volume, trading_value, vwap,
                buy_price, sell_price, ranking_score,
                raw_json, metrics_json
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
        """, (
            scan_id,
            board["Symbol"],
            board["Exchange"],
            fetched_at,
            board.get("CurrentPriceTime"),
            board.get("SecurityType"),
            board.get("CurrentPrice"),
            board.get("PreviousClose"),
            board.get("OpeningPrice"),
            board.get("HighPrice"),
            board.get("LowPrice"),
            board.get("TradingVolume"),
            board.get("TradingValue"),
            board.get("VWAP"),
            metrics.get("buy_price"),
            metrics.get("sell_price"),
            score,
            json.dumps(board, ensure_ascii=False),
            json.dumps(metrics, ensure_ascii=False)
        ))


if __name__ == "__main__":

    init_stock_db()
    print("Stock database initialized")
