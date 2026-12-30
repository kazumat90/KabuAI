import json
import time
import requests

from ai_config import AIConfig
from ai_evidence import build_evidence

from ai_database import (
    init_ai_db,
    start_ai_run,
    finish_ai_run,
    fail_ai_run
)

from pipeline_database import get_latest_pipeline
from pipeline_lock import exclusive_operation


class AIAnalysisError(Exception):
    pass


def prepare_candidates(stocks):

    candidates = []

    for stock in stocks:

        daily = stock["daily"]
        intraday = stock["intraday"]

        candidates.append({
            "symbol": stock["symbol"],
            "name": stock["name"],
            "price": stock["current_price"],
            "cost": stock["minimum_cost"],
            "ranking_score": stock["ranking_score"],
            "daily_score": stock["daily_score"],
            "intraday_score": stock["intraday_score"],
            "total_score": stock["total_score"],
            "daily_rsi": daily["rsi"],
            "daily_macd_hist": daily["macd_histogram"],
            "intraday_rsi": intraday["rsi"],
            "intraday_macd_hist": intraday["macd_histogram"],
            "intraday_volume_ratio": intraday["volume_ratio"],
            "intraday_atr_rate": intraday["atr_rate"],
            "intraday_return_5": intraday["return_5"],
            "evidence": build_evidence(stock)
        })

    return candidates


def build_prompt(candidates):

    compact = []

    for stock in candidates:

        row = dict(stock)

        row["evidence"] = list(
            stock["evidence"]
        )

        compact.append(row)

    return """
You are a stock intraday analysis assistant.

Compare historical candidates for paper trading.

Rules:
- Use only supplied numerical data and evidence codes.
- Classify every symbol exactly once.
- BUY means hypothetical purchase proposal.
- WAIT means monitor without purchasing.
- SKIP means reject.
- Select at most two BUY candidates.
- Zero BUY candidates is acceptable.
- Confidence is subjective, integer 0 to 100.
- Select one to three evidence codes per symbol.
- Use only evidence codes supplied for that symbol.
- Consider trend, momentum, volume and volatility.
- Evidence must support the decision.
- High total score alone does not justify BUY.
- Do not invent information.
- Return JSON only.

Candidates:
""" + json.dumps(
        compact,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False
    )


def build_schema(candidates):

    symbols = [
        stock["symbol"]
        for stock in candidates
    ]

    codes = sorted({
        code
        for stock in candidates
        for code in stock["evidence"]
    })

    return {
        "type": "object",
        "properties": {
            "decisions": {
                "type": "array",
                "minItems": len(symbols),
                "maxItems": len(symbols),
                "items": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "enum": symbols
                        },
                        "decision": {
                            "type": "string",
                            "enum": [
                                "BUY", "WAIT", "SKIP"
                            ]
                        },
                        "confidence": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": 100
                        },
                        "evidence": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 3,
                            "items": {
                                "type": "string",
                                "enum": codes
                            }
                        }
                    },
                    "required": [
                        "symbol",
                        "decision",
                        "confidence",
                        "evidence"
                    ],
                    "additionalProperties": False
                }
            }
        },
        "required": ["decisions"],
        "additionalProperties": False
    }


def validate_decisions(output, candidates):

    expected = {
        row["symbol"]: row
        for row in candidates
    }

    if len(expected) != len(candidates):

        raise AIAnalysisError(
            "Duplicate input symbols"
        )

    if (
        not isinstance(output, dict)
        or set(output) != {"decisions"}
    ):

        raise AIAnalysisError(
            "Invalid response object"
        )

    decisions = output["decisions"]

    if (
        not isinstance(decisions, list)
        or len(decisions) != len(expected)
    ):

        raise AIAnalysisError(
            "Decision count mismatch"
        )

    seen = set()
    validated = []
    buy_count = 0

    for row in decisions:

        if (
            not isinstance(row, dict)
            or set(row) != {
                "symbol",
                "decision",
                "confidence",
                "evidence"
            }
        ):

            raise AIAnalysisError(
                "Invalid decision object"
            )

        symbol = row["symbol"]
        decision = row["decision"]
        confidence = row["confidence"]
        codes = row["evidence"]

        if (
            not isinstance(symbol, str)
            or symbol not in expected
            or symbol in seen
        ):

            raise AIAnalysisError(
                "Invalid or duplicate symbol"
            )

        seen.add(symbol)

        if decision not in (
            "BUY", "WAIT", "SKIP"
        ):

            raise AIAnalysisError(
                "Invalid decision"
            )

        if (
            type(confidence) is not int
            or not 0 <= confidence <= 100
        ):

            raise AIAnalysisError(
                "Invalid confidence"
            )

        if (
            not isinstance(codes, list)
            or not 1 <= len(codes) <= 3
            or not all(
                isinstance(code, str)
                for code in codes
            )
        ):

            raise AIAnalysisError(
                "Invalid evidence list"
            )

        if len(set(codes)) != len(codes):

            raise AIAnalysisError(
                "Duplicate evidence"
            )

        stock = expected[symbol]

        if not all(
            code in stock["evidence"]
            for code in codes
        ):

            raise AIAnalysisError(
                f"Unknown evidence for {symbol}"
            )

        if decision == "BUY":
            buy_count += 1

        validated.append({
            "symbol": symbol,
            "name": stock["name"],
            "decision": decision,
            "confidence": confidence,
            "price": stock["price"],
            "minimum_cost": stock["cost"],
            "total_score": stock["total_score"],
            "evidence": codes,
            "reasons": [
                stock["evidence"][code]
                for code in codes
            ]
        })

    if seen != set(expected):

        raise AIAnalysisError(
            "Missing symbols"
        )

    if buy_count > AIConfig.MAX_BUY:

        raise AIAnalysisError(
            "Too many BUY decisions"
        )

    return validated


def request_analysis(candidates):

    payload = {
        "model": AIConfig.MODEL,
        "prompt": build_prompt(candidates),
        "format": build_schema(candidates),
        "stream": False,
        "think": False,
        "options": {
            "temperature": AIConfig.TEMPERATURE,
            "num_ctx": AIConfig.NUM_CTX,
            "num_predict": AIConfig.NUM_PREDICT,
            "seed": AIConfig.SEED
        }
    }

    with requests.Session() as session:

        session.trust_env = False

        response = session.post(
            AIConfig.BASE_URL + "/api/generate",
            json=payload,
            timeout=(5, AIConfig.TIMEOUT),
            allow_redirects=False
        )

        if response.status_code != 200:

            raise AIAnalysisError(
                f"Ollama HTTP {response.status_code}"
            )

        result = response.json()

    if (
        result.get("done") is not True
        or result.get("done_reason") != "stop"
    ):

        raise AIAnalysisError(
            "Incomplete AI response"
        )

    try:

        output = json.loads(
            result["response"]
        )

    except (ValueError, TypeError, KeyError):

        raise AIAnalysisError(
            "Invalid AI JSON response"
        ) from None

    return output, result


@exclusive_operation
def run_ai_analysis(expected_pipeline_id=None):

    if AIConfig.MODE != "PAPER":

        raise AIAnalysisError(
            "PAPER mode required"
        )

    pipeline = get_latest_pipeline()

    if (
        not pipeline
        or pipeline["status"] != "SUCCESS"
    ):

        raise AIAnalysisError(
            "No successful pipeline"
        )

    if expected_pipeline_id is not None:

        if pipeline["id"] != expected_pipeline_id:

            raise AIAnalysisError(
                "Pipeline ID mismatch"
            )

        if pipeline["result"].get("execution_mode") != "LIVE":

            raise AIAnalysisError(
                "LIVE pipeline required"
            )


    candidates = prepare_candidates(
        pipeline["result"]["candidates"]
    )

    if len(candidates) > 10:

        raise AIAnalysisError(
            "Too many input candidates"
        )

    init_ai_db()

    run_id = start_ai_run(
        pipeline["id"],
        AIConfig.MODEL,
        candidates
    )

    started = time.monotonic()

    try:

        print(
            "[AI] Pipeline:", pipeline["id"],
            flush=True
        )

        print(
            "[AI] Candidates:", len(candidates),
            flush=True
        )

        if candidates:

            output, metadata = request_analysis(
                candidates
            )

            decisions = validate_decisions(
                output,
                candidates
            )

        else:

            decisions = []
            metadata = {}

        decisions.sort(
            key=lambda row: (
                {"BUY": 0, "WAIT": 1, "SKIP": 2}[
                    row["decision"]
                ],
                -row["total_score"],
                row["symbol"]
            )
        )

        result = {
            "ai_run_id": run_id,
            "pipeline_id": pipeline["id"],
            "mode": "HISTORICAL_REVIEW",
            "model": AIConfig.MODEL,
            "candidate_count": len(candidates),
            "buy_count": sum(
                row["decision"] == "BUY"
                for row in decisions
            ),
            "wait_count": sum(
                row["decision"] == "WAIT"
                for row in decisions
            ),
            "skip_count": sum(
                row["decision"] == "SKIP"
                for row in decisions
            ),
            "elapsed_seconds": round(
                time.monotonic() - started, 3
            ),
            "input_tokens": metadata.get(
                "prompt_eval_count", 0
            ),
            "output_tokens": metadata.get(
                "eval_count", 0
            ),
            "decisions": decisions
        }

        finish_ai_run(run_id, result)

        return result

    except Exception as error:

        fail_ai_run(run_id, error)

        raise


if __name__ == "__main__":

    result = run_ai_analysis()

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=2
    ))

