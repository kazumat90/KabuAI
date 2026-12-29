import math

from database import connect_db, now


def init_history_db():

    with connect_db() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS stock_candles (
                symbol TEXT NOT NULL,
                exchange INTEGER NOT NULL,
                interval TEXT NOT NULL,
                candle_time TEXT NOT NULL,

                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL NOT NULL,

                adjusted_close REAL,
                dividends REAL,
                stock_splits REAL,

                source TEXT NOT NULL,
                fetched_at TEXT NOT NULL,

                PRIMARY KEY (
                    symbol,
                    exchange,
                    interval,
                    candle_time,
                    source
                )
            );

            CREATE INDEX IF NOT EXISTS idx_candle_history
            ON stock_candles (
                symbol,
                exchange,
                interval,
                source,
                candle_time
            );
        """)


def optional_float(value):

    try:

        value = float(value)

        return value if math.isfinite(value) else None

    except (TypeError, ValueError):

        return None


def save_candles(
    symbol,
    interval,
    df,
    exchange=1,
    source="YAHOO_FINANCE"
):

    fetched_at = now()

    rows = []

    for timestamp, row in df.iterrows():

        rows.append((
            symbol,
            exchange,
            interval,
            timestamp.isoformat(),
            float(row["Open"]),
            float(row["High"]),
            float(row["Low"]),
            float(row["Close"]),
            float(row["Volume"]),
            optional_float(row.get("Adj Close")),
            optional_float(row.get("Dividends")),
            optional_float(row.get("Stock Splits")),
            source,
            fetched_at
        ))

    with connect_db() as conn:

        conn.executemany("""
            INSERT INTO stock_candles (
                symbol,
                exchange,
                interval,
                candle_time,
                open,
                high,
                low,
                close,
                volume,
                adjusted_close,
                dividends,
                stock_splits,
                source,
                fetched_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?
            )

            ON CONFLICT (
                symbol,
                exchange,
                interval,
                candle_time,
                source
            )

            DO UPDATE SET
                open = excluded.open,
                high = excluded.high,
                low = excluded.low,
                close = excluded.close,
                volume = excluded.volume,
                adjusted_close = excluded.adjusted_close,
                dividends = excluded.dividends,
                stock_splits = excluded.stock_splits,
                fetched_at = excluded.fetched_at

        """, rows)

    return len(rows)


def load_candles(
    symbol,
    interval,
    exchange=1,
    source="YAHOO_FINANCE",
    limit=1000
):

    import pandas as pd

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT *
            FROM stock_candles

            WHERE symbol = ?
              AND exchange = ?
              AND interval = ?
              AND source = ?

            ORDER BY candle_time DESC

            LIMIT ?

        """, (
            symbol,
            exchange,
            interval,
            source,
            limit
        )).fetchall()

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(
        [dict(row) for row in rows]
    )

    df["candle_time"] = pd.to_datetime(
        df["candle_time"],
        utc=True
    ).dt.tz_convert("Asia/Tokyo")

    return df.set_index(
        "candle_time"
    ).sort_index()


if __name__ == "__main__":

    init_history_db()

    print("History database initialized")


def load_fresh_candles(
    symbol,
    interval,
    fetched_since,
    exchange=1,
    source="YAHOO_FINANCE"
):

    import pandas as pd

    cutoff = pd.Timestamp(fetched_since)

    if cutoff.tzinfo is None:
        raise ValueError("Timezone required")

    cutoff = cutoff.tz_convert("UTC")

    df = load_candles(
        symbol,
        interval,
        exchange=exchange,
        source=source,
        limit=1000
    )

    if df.empty:
        return df

    fetched_times = pd.to_datetime(
        df["fetched_at"],
        utc=True,
        errors="coerce"
    )

    valid = (
        fetched_times.notna()
        & (fetched_times >= cutoff)
    )

    return df.loc[valid].copy()

