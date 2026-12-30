import json

from database import connect_db, now


def init_ai_db():

    with connect_db() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS ai_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pipeline_id INTEGER NOT NULL,
                model TEXT NOT NULL,
                mode TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                candidate_count INTEGER DEFAULT 0,
                buy_count INTEGER DEFAULT 0,
                elapsed_seconds REAL,
                input_tokens INTEGER,
                output_tokens INTEGER,
                input_json TEXT NOT NULL,
                result_json TEXT,
                error TEXT
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_ai_pipeline
            ON ai_runs(pipeline_id)
        """)


def start_ai_run(pipeline_id, model, candidates):

    with connect_db() as conn:

        cursor = conn.execute("""
            INSERT INTO ai_runs (
                pipeline_id,
                model,
                mode,
                started_at,
                status,
                candidate_count,
                input_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            pipeline_id,
            model,
            "HISTORICAL_REVIEW",
            now(),
            "RUNNING",
            len(candidates),
            json.dumps(
                candidates,
                ensure_ascii=False,
                allow_nan=False
            )
        ))

        return cursor.lastrowid


def finish_ai_run(run_id, result):

    with connect_db() as conn:

        conn.execute("""
            UPDATE ai_runs
            SET finished_at = ?,
                status = 'SUCCESS',
                buy_count = ?,
                elapsed_seconds = ?,
                input_tokens = ?,
                output_tokens = ?,
                result_json = ?
            WHERE id = ?
        """, (
            now(),
            result["buy_count"],
            result["elapsed_seconds"],
            result["input_tokens"],
            result["output_tokens"],
            json.dumps(
                result,
                ensure_ascii=False,
                allow_nan=False
            ),
            run_id
        ))


def fail_ai_run(run_id, error):

    with connect_db() as conn:

        conn.execute("""
            UPDATE ai_runs
            SET finished_at = ?,
                status = 'FAILED',
                error = ?
            WHERE id = ?
        """, (
            now(),
            str(error),
            run_id
        ))


def get_latest_ai_run():

    init_ai_db()

    with connect_db() as conn:

        row = conn.execute("""
            SELECT *
            FROM ai_runs
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()

    if row is None:
        return None

    result = dict(row)

    result["input"] = json.loads(
        result.pop("input_json")
    )

    raw = result.pop("result_json")

    result["result"] = (
        json.loads(raw) if raw else None
    )

    return result
