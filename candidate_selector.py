from pipeline_lock import exclusive_operation

import math

import pandas as pd

from database import get_latest_scan
from stock_database import get_analyzed_stocks
from stock_filter import filter_stocks

from history_database import load_candles, load_fresh_candles

from technical_analyzer import (
    analyze_history,
    TechnicalError
)

from technical_scorer import (
    score_technical,
    calculate_total_score
)


@exclusive_operation
def select_candidates(
    limit=10,
    min_score=55,
    budget=500000,
    fetched_since=None,
    history_batch=None,
    allowed_symbols=None
):

    if not isinstance(limit, int) or not 1 <= limit <= 10:
        raise ValueError("Invalid limit")

    if not math.isfinite(min_score) or not 0 <= min_score <= 100:
        raise ValueError("Invalid minimum score")

    if not math.isfinite(budget) or not 0 < budget <= 100000000:
        raise ValueError("Invalid budget")

    scan = get_latest_scan()

    if not scan or scan["status"] != "SUCCESS":

        return {
            "scan_id": None,
            "mode": "HISTORICAL_REVIEW",
            "scored_count": 0,
            "candidate_count": 0,
            "candidates": [],
            "excluded": []
        }

    stocks = filter_stocks(
        get_analyzed_stocks(scan["id"]),
        budget=budget
    )

    if allowed_symbols is not None:

        stocks = [
            stock
            for stock in stocks
            if stock["symbol"] in allowed_symbols
        ]

    results = []
    excluded = []

    for stock in stocks:

        symbol = stock["symbol"]

        if not stock["passed"]:

            excluded.append({
                "symbol": symbol,
                "name": stock["symbol_name"],
                "reasons": stock["reasons"]
            })

            continue

        try:

            if history_batch is not None:

                from history_validation import validate_history

                frames = history_batch["frames"].get(symbol)

                if frames is None:
                    raise TechnicalError("Missing batch symbol")

                daily_df, intraday_df = validate_history(
                    frames["1d"],
                    frames["5m"],
                    stock["price_time"],
                    stock["fetched_at"]
                )

            elif fetched_since is None:

                daily_df = load_candles(symbol, "1d")
                intraday_df = load_candles(symbol, "5m")

            else:

                daily_df = load_fresh_candles(
                    symbol, "1d", fetched_since
                )

                intraday_df = load_fresh_candles(
                    symbol, "5m", fetched_since
                )

            if daily_df.empty or intraday_df.empty:
                raise TechnicalError("History unavailable")

            # Prevent using candles after the stock snapshot.

            cutoff = pd.Timestamp(stock["fetched_at"])

            if cutoff.tzinfo is None:
                raise TechnicalError("Missing snapshot timezone")

            cutoff = cutoff.tz_convert("Asia/Tokyo")

            daily_df = daily_df.loc[
                daily_df.index.normalize()
                + pd.Timedelta(hours=15, minutes=30)
                <= cutoff
            ]

            intraday_df = intraday_df.loc[
                intraday_df.index
                + pd.Timedelta(minutes=5)
                <= cutoff
            ]

            daily = analyze_history(daily_df, "1d")

            intraday = analyze_history(
                intraday_df, "5m"
            )

            price_time = pd.Timestamp(stock["price_time"])

            if pd.isna(price_time) or price_time.tzinfo is None:
                raise TechnicalError("Invalid price time")

            price_time = price_time.tz_convert("Asia/Tokyo")

            latest_intraday = intraday_df.index[-1]

            if latest_intraday.date() != price_time.date():
                raise TechnicalError("Intraday date mismatch")

            gap = (
                price_time
                - latest_intraday
                - pd.Timedelta(minutes=5)
            ).total_seconds()

            if gap < 0 or gap > 900:
                raise TechnicalError("Intraday time mismatch")

            daily_result = score_technical(daily)

            intraday_result = score_technical(
                intraday
            )

            total = calculate_total_score(
                stock["ranking_score"],
                daily_result["score"],
                intraday_result["score"]
            )

            results.append({
                "symbol": symbol,
                "name": stock["symbol_name"],
                "current_price": stock["current_price"],
                "minimum_cost": stock["metrics"]["minimum_cost"],
                "ranking_score": stock["ranking_score"],
                "daily_score": daily_result["score"],
                "intraday_score": intraday_result["score"],
                "total_score": total,
                "daily": daily,
                "intraday": intraday,
                "price_time": stock["price_time"],
                "fetched_at": stock["fetched_at"]
            })

        except (TechnicalError, ValueError, TypeError) as error:

            excluded.append({
                "symbol": symbol,
                "name": stock["symbol_name"],
                "reasons": [str(error)]
            })

    results.sort(
        key=lambda row: (
            -row["total_score"],
            -row["intraday_score"],
            row["symbol"]
        )
    )

    candidates = []

    for stock in results:

        if stock["total_score"] < min_score:

            reason = "最低総合スコア未満"

        elif len(candidates) >= limit:

            reason = "候補数上限"

        else:

            candidates.append({
                **stock,
                "rank": len(candidates) + 1
            })

            continue

        excluded.append({
            "symbol": stock["symbol"],
            "name": stock["name"],
            "reasons": [reason]
        })

    return {
        "scan_id": scan["id"],
        "mode": "HISTORICAL_REVIEW",
        "scored_count": len(results),
        "candidate_count": len(candidates),
        "candidates": candidates,
        "excluded": excluded
    }


if __name__ == "__main__":

    result = select_candidates()

    print("Scan ID:", result["scan_id"])
    print("Mode:", result["mode"])
    print("Scored:", result["scored_count"])
    print("Candidates:", result["candidate_count"])

    print("\n===== CANDIDATES =====")

    for row in result["candidates"]:

        print(
            row["rank"],
            row["symbol"],
            row["name"],
            "Score:", row["total_score"],
            "Cost:", row["minimum_cost"]
        )

    print("\n===== EXCLUDED =====")

    for row in result["excluded"]:

        print(
            row["symbol"],
            row["name"],
            " / ".join(row["reasons"])
        )




