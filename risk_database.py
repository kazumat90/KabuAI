import json

from database import connect_db, now


def encode(value):

    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False
    )


def init_risk_db():

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS risk_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pipeline_id INTEGER NOT NULL,
                ai_run_id INTEGER NOT NULL,
                mode TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                initial_capital REAL NOT NULL,
                approved_count INTEGER DEFAULT 0,
                rejected_count INTEGER DEFAULT 0,
                total_investment REAL DEFAULT 0,
                remaining_cash REAL,
                total_estimated_risk REAL DEFAULT 0,
                config_json TEXT NOT NULL,
                result_json TEXT,
                error TEXT,
                FOREIGN KEY (pipeline_id)
                    REFERENCES pipeline_runs(id),
                FOREIGN KEY (ai_run_id)
                    REFERENCES ai_runs(id)
            );

            CREATE TABLE IF NOT EXISTS risk_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                risk_run_id INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                symbol_name TEXT,
                status TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                entry_price REAL,
                stop_price REAL,
                target_price REAL,
                investment REAL,
                estimated_loss REAL,
                estimated_profit REAL,
                result_json TEXT NOT NULL,
                UNIQUE(risk_run_id, symbol),
                FOREIGN KEY (risk_run_id)
                    REFERENCES risk_runs(id)
            );

            CREATE UNIQUE INDEX IF NOT EXISTS
                idx_risk_market_once
            ON risk_runs(ai_run_id)
            WHERE mode = 'MARKET';


            CREATE INDEX IF NOT EXISTS idx_risk_ai
                ON risk_runs(ai_run_id);

            CREATE INDEX IF NOT EXISTS idx_risk_pipeline
                ON risk_runs(pipeline_id);
        """)


def start_risk_run(
    pipeline_id,
    ai_run_id,
    mode,
    capital,
    settings
):

    with connect_db() as conn:

        cursor = conn.execute("""
            INSERT INTO risk_runs (
                pipeline_id,
                ai_run_id,
                mode,
                started_at,
                status,
                initial_capital,
                config_json
            )
            VALUES (?, ?, ?, ?, 'RUNNING', ?, ?)
        """, (
            pipeline_id,
            ai_run_id,
            mode,
            now(),
            capital,
            encode(settings)
        ))

        return cursor.lastrowid


def finish_risk_run(run_id, result):

    with connect_db() as conn:

        for item in result["items"]:

            conn.execute("""
                INSERT INTO risk_items (
                    risk_run_id,
                    symbol,
                    symbol_name,
                    status,
                    quantity,
                    entry_price,
                    stop_price,
                    target_price,
                    investment,
                    estimated_loss,
                    estimated_profit,
                    result_json
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?
                )
            """, (
                run_id,
                item["symbol"],
                item["name"],
                item["status"],
                item["quantity"],
                item.get("entry_price"),
                item.get("stop_price"),
                item.get("target_price"),
                item.get("investment"),
                item.get("estimated_loss"),
                item.get("estimated_profit"),
                encode(item)
            ))

        cursor = conn.execute("""
            UPDATE risk_runs
            SET finished_at = ?,
                status = 'SUCCESS',
                approved_count = ?,
                rejected_count = ?,
                total_investment = ?,
                remaining_cash = ?,
                total_estimated_risk = ?,
                result_json = ?
            WHERE id = ?
              AND status = 'RUNNING'
        """, (
            now(),
            result["approved_count"],
            result["rejected_count"],
            result["total_investment"],
            result["remaining_cash"],
            result["total_estimated_risk"],
            encode(result),
            run_id
        ))

        if cursor.rowcount != 1:

            raise RuntimeError(
                "Invalid risk run state"
            )


def fail_risk_run(run_id, error):

    with connect_db() as conn:

        conn.execute("""
            UPDATE risk_runs
            SET finished_at = ?,
                status = 'FAILED',
                error = ?
            WHERE id = ?
              AND status = 'RUNNING'
        """, (
            now(),
            str(error),
            run_id
        ))


def get_latest_risk_run():

    init_risk_db()

    with connect_db() as conn:

        row = conn.execute("""
            SELECT *
            FROM risk_runs
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()

    if row is None:

        return None

    result = dict(row)

    result["config"] = json.loads(
        result.pop("config_json")
    )

    raw = result.pop("result_json")

    result["result"] = (
        json.loads(raw) if raw else None
    )

    return result
