import sqlite3
import json
from pathlib import Path
from datetime import datetime
from contextlib import contextmanager

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "kabuai.sqlite3"


def now():
    return datetime.now().astimezone().isoformat()


@contextmanager
def connect_db():

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        yield conn
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def init_db():

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS scan_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                stock_count INTEGER DEFAULT 0,
                error TEXT
            );

            CREATE TABLE IF NOT EXISTS ranking_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_id INTEGER NOT NULL,
                ranking_type INTEGER NOT NULL,
                exchange TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                row_count INTEGER NOT NULL,
                raw_json TEXT NOT NULL,
                FOREIGN KEY (scan_id)
                    REFERENCES scan_runs(id)
            );

            CREATE TABLE IF NOT EXISTS ranking_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_id INTEGER NOT NULL,
                rank INTEGER,
                symbol TEXT NOT NULL,
                symbol_name TEXT,
                exchange_name TEXT,
                current_price REAL,
                raw_json TEXT NOT NULL,
                FOREIGN KEY (snapshot_id)
                    REFERENCES ranking_snapshots(id)
            );

            CREATE INDEX IF NOT EXISTS idx_ranking_symbol
                ON ranking_items(symbol);

            CREATE INDEX IF NOT EXISTS idx_ranking_snapshot
                ON ranking_items(snapshot_id);

            CREATE INDEX IF NOT EXISTS idx_snapshot_scan
                ON ranking_snapshots(scan_id);
        """)


def start_scan():

    with connect_db() as conn:

        cursor = conn.execute("""
            INSERT INTO scan_runs (
                started_at, status
            ) VALUES (?, ?)
        """, (now(), "RUNNING"))

        return cursor.lastrowid


def finish_scan(scan_id, status, stock_count=0, error=None):

    with connect_db() as conn:

        conn.execute("""
            UPDATE scan_runs
            SET finished_at = ?,
                status = ?,
                stock_count = ?,
                error = ?
            WHERE id = ?
        """, (
            now(),
            status,
            stock_count,
            error,
            scan_id
        ))


def save_ranking(scan_id, ranking_type, exchange, rows):

    with connect_db() as conn:

        cursor = conn.execute("""
            INSERT INTO ranking_snapshots (
                scan_id,
                ranking_type,
                exchange,
                fetched_at,
                row_count,
                raw_json
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            scan_id,
            ranking_type,
            exchange,
            now(),
            len(rows),
            json.dumps(rows, ensure_ascii=False)
        ))

        snapshot_id = cursor.lastrowid

        for row in rows:

            symbol = str(row.get("Symbol") or "").strip()

            if not symbol:
                continue

            conn.execute("""
                INSERT INTO ranking_items (
                    snapshot_id,
                    rank,
                    symbol,
                    symbol_name,
                    exchange_name,
                    current_price,
                    raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                snapshot_id,
                row.get("No"),
                symbol,
                row.get("SymbolName"),
                row.get("ExchangeName"),
                row.get("CurrentPrice"),
                json.dumps(row, ensure_ascii=False)
            ))

        return snapshot_id


def get_latest_scan():

    with connect_db() as conn:

        row = conn.execute("""
            SELECT *
            FROM scan_runs
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()

        return dict(row) if row else None


if __name__ == "__main__":

    init_db()
    print("Database initialized:", DB_PATH)
