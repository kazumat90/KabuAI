import argparse
import json

from decimal import Decimal

from database import connect_db
from config import Config
from risk_config import RiskConfig as C
from risk_manager import evaluate_trade

from market_execution_guard import (
    validate_market_source
)

from market_risk_collector import (
    evaluate_latest_market
)
from pipeline_lock import exclusive_operation

from risk_database import (
    init_risk_db,
    start_risk_run,
    finish_risk_run,
    fail_risk_run
)


class RiskExecutionError(Exception):
    pass


def load_source(ai_run_id=None):

    with connect_db() as conn:

        if ai_run_id is None:

            ai = conn.execute("""
                SELECT *
                FROM ai_runs
                ORDER BY id DESC
                LIMIT 1
            """).fetchone()

        else:

            ai = conn.execute("""
                SELECT *
                FROM ai_runs
                WHERE id = ?
            """, (ai_run_id,)).fetchone()

        if ai is None or ai["status"] != "SUCCESS":

            raise RiskExecutionError(
                "No successful AI run"
            )

        pipeline = conn.execute("""
            SELECT *
            FROM pipeline_runs
            WHERE id = ?
        """, (ai["pipeline_id"],)).fetchone()

        if (
            pipeline is None
            or pipeline["status"] != "SUCCESS"
        ):

            raise RiskExecutionError(
                "No successful source pipeline"
            )

    ai = dict(ai)
    pipeline = dict(pipeline)

    ai["result"] = json.loads(
        ai["result_json"]
    )

    pipeline["result"] = json.loads(
        pipeline["result_json"]
    )

    return ai, pipeline


def validate_source(ai, pipeline):

    result = ai["result"]

    if (
        result["pipeline_id"] != pipeline["id"]
        or ai["pipeline_id"] != pipeline["id"]
        or result["ai_run_id"] != ai["id"]
    ):

        raise RiskExecutionError(
            "Source ID mismatch"
        )

    candidates = pipeline["result"]["candidates"]

    decisions = result["decisions"]

    stocks = {
        row["symbol"]: row
        for row in candidates
    }

    symbols = [
        row["symbol"]
        for row in decisions
    ]

    if (
        len(stocks) != len(candidates)
        or len(symbols) != len(set(symbols))
        or set(symbols) != set(stocks)
        or len(candidates) > 10
        or len(candidates) != ai["candidate_count"]
        or len(candidates) != pipeline["candidate_count"]
    ):

        raise RiskExecutionError(
            "Candidate mismatch"
        )

    for decision in decisions:

        if decision["decision"] not in (
            "BUY", "WAIT", "SKIP"
        ):

            raise RiskExecutionError(
                "Invalid AI decision"
            )

    buys = [
        row for row in decisions
        if row["decision"] == "BUY"
    ]

    if (
        len(buys) > 2
        or len(buys) != ai["buy_count"]
        or len(buys) != result["buy_count"]
    ):

        raise RiskExecutionError(
            "Invalid BUY count"
        )

    buys.sort(
        key=lambda row: (
            -stocks[row["symbol"]]["total_score"],
            row["symbol"]
        )
    )

    return stocks, buys


def get_settings():

    return {
        key: value
        for key, value in vars(C).items()
        if key.isupper()
        and type(value) in (
            int, float, str, bool
        )
    }


@exclusive_operation
def run_risk(ai_run_id=None, mode="REVIEW"):

    if (
        C.MODE != "PAPER"
        or Config.TRADING_MODE != "PAPER"
    ):

        raise RiskExecutionError(
            "PAPER mode required"
        )

    if mode not in ("REVIEW", "MARKET"):

        raise RiskExecutionError(
            "Invalid execution mode"
        )

    if mode == "MARKET" and ai_run_id is None:

        raise RiskExecutionError(
            "Explicit AI Run ID required"
        )

    init_risk_db()

    ai, pipeline = load_source(ai_run_id)

    stocks, buys = validate_source(
        ai,
        pipeline
    )

    if mode == "MARKET":

        validate_market_source(ai, pipeline)

    settings = get_settings()

    capital = Decimal(
        str(C.INITIAL_CAPITAL)
    )

    run_id = start_risk_run(
        pipeline["id"],
        ai["id"],
        mode,
        float(capital),
        settings
    )

    try:

        cash = capital
        exposure = Decimal("0")
        risk_used = Decimal("0")

        positions = 0
        items = []

        for decision in buys:

            stock = stocks[decision["symbol"]]

            account = {
                "equity": float(capital),
                "available_cash": float(cash),
                "current_exposure": float(exposure),
                "daily_risk_used": float(risk_used),
                "position_count": positions
            }

            if mode == "MARKET":

                item = evaluate_latest_market(
                    stock=stock,
                    decision=decision,
                    ai=ai,
                    pipeline=pipeline,
                    **account
                )

            else:

                item = evaluate_trade(
                    stock=stock,
                    decision=decision,
                    **account
                )

            if item["order_allowed"] is not False:

                raise RiskExecutionError(
                    "Order permission violation"
                )

            if item["status"] == "APPROVED":

                investment = Decimal(
                    str(item["investment"])
                )

                loss = Decimal(
                    str(item["estimated_loss"])
                )

                cash -= investment
                exposure += investment
                risk_used += loss
                positions += 1

            items.append(item)

        result = {
            "risk_run_id": run_id,
            "pipeline_id": pipeline["id"],
            "ai_run_id": ai["id"],
            "mode": mode,
            "initial_capital": float(capital),
            "buy_count": len(buys),
            "approved_count": positions,
            "rejected_count": len(buys) - positions,
            "total_investment": float(exposure),
            "remaining_cash": float(cash),
            "total_estimated_risk": float(risk_used),
            "order_allowed": False,
            "items": items
        }

        finish_risk_run(run_id, result)

        return result

    except Exception as error:

        fail_risk_run(run_id, error)

        raise


def run_risk_review(ai_run_id=None):

    return run_risk(
        ai_run_id=ai_run_id,
        mode="REVIEW"
    )


def run_risk_market(ai_run_id):

    return run_risk(
        ai_run_id=ai_run_id,
        mode="MARKET"
    )


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--ai-run-id",
        type=int
    )

    args = parser.parse_args()

    result = run_risk_review(
        ai_run_id=args.ai_run_id
    )

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        allow_nan=False
    ))

    print("Historical review only. No orders.")

