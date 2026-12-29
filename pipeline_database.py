import json

from database import connect_db, now


def init_pipeline_db():

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS pipeline_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_id INTEGER,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                stage TEXT NOT NULL,
                ranking_count INTEGER DEFAULT 0,
                screened_count INTEGER DEFAULT 0,
                collected_count INTEGER DEFAULT 0,
                filtered_count INTEGER DEFAULT 0,
                history_count INTEGER DEFAULT 0,
                candidate_count INTEGER DEFAULT 0,
                result_json TEXT,
                error TEXT
            );
        """)


def start_pipeline():

    with connect_db() as conn:

        cursor = conn.execute("""
            INSERT INTO pipeline_runs (
                started_at,
                status,
                stage
            ) VALUES (?, ?, ?)
        """, (
            now(),
            "RUNNING",
            "START"
        ))

        return cursor.lastrowid


def update_pipeline(run_id, **values):

    allowed = {
        "scan_id",
        "finished_at",
        "status",
        "stage",
        "ranking_count",
        "screened_count",
        "collected_count",
        "filtered_count",
        "history_count",
        "candidate_count",
        "result_json",
        "error"
    }

    if not values:
        return

    if not set(values).issubset(allowed):
        raise ValueError("Invalid pipeline fields")

    assignments = ", ".join(
        key + " = ?"
        for key in values
    )

    with connect_db() as conn:

        conn.execute(
            "UPDATE pipeline_runs SET "
            + assignments
            + " WHERE id = ?",
            (*values.values(), run_id)
        )


def finish_pipeline(run_id, result):

    update_pipeline(
        run_id,
        finished_at=now(),
        status="SUCCESS",
        stage="FINISH",
        candidate_count=result["candidate_count"],
        result_json=json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False
        )
    )


def get_latest_pipeline():

    with connect_db() as conn:

        row = conn.execute("""
            SELECT *
            FROM pipeline_runs
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()

    if row is None:
        return None

    result = dict(row)

    raw = result.pop("result_json")

    result["result"] = (
        json.loads(raw) if raw else None
    )

    return result


if __name__ == "__main__":

    init_pipeline_db()

    print("Pipeline database initialized")
