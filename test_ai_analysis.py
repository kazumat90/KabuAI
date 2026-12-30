import json
import time
import requests

from pipeline_database import get_latest_pipeline


MODEL = "qwen3.5:4b"
URL = "http://127.0.0.1:11434/api/generate"


run = get_latest_pipeline()

if not run or run["status"] != "SUCCESS":
    raise SystemExit("No successful pipeline")

data = run["result"]

candidates = []

for stock in data["candidates"]:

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
        "daily_bullish": daily["bullish_alignment"],
        "intraday_rsi": intraday["rsi"],
        "intraday_macd_hist": intraday["macd_histogram"],
        "intraday_volume_ratio": intraday["volume_ratio"],
        "intraday_atr_rate": intraday["atr_rate"],
        "intraday_return_5": intraday["return_5"],
        "intraday_bullish": intraday["bullish_alignment"]
    })

if not candidates:
    raise SystemExit("No candidates")

prompt = """
You are a Japanese stock intraday analysis assistant.

Analyze the supplied historical candidates for paper trading.

Rules:
- Use only the supplied numerical data.
- Compare all candidates.
- Consider momentum, trend, volume and volatility.
- High scores alone do not justify BUY.
- BUY means a hypothetical purchase proposal.
- WAIT means monitor without purchasing.
- SKIP means reject.
- Select at most two BUY candidates.
- Zero BUY candidates is acceptable.
- Return exactly one decision for every symbol.
- Do not invent market news or financial information.
- Confidence is a subjective assessment from 0 to 100.
- Write a short reason in Japanese, within 30 characters.
- Return JSON only.

Candidates:
""" + json.dumps(
    candidates,
    ensure_ascii=False,
    separators=(",", ":"),
    allow_nan=False
)

schema = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "enum": [
                            row["symbol"]
                            for row in candidates
                        ]
                    },
                    "decision": {
                        "type": "string",
                        "enum": ["BUY", "WAIT", "SKIP"]
                    },
                    "confidence": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 100
                    },
                    "reason": {
                        "type": "string"
                    }
                },
                "required": [
                    "symbol",
                    "decision",
                    "confidence",
                    "reason"
                ],
                "additionalProperties": False
            }
        }
    },
    "required": ["decisions"],
    "additionalProperties": False
}

payload = {
    "model": MODEL,
    "prompt": prompt,
    "stream": False,
    "think": False,
    "format": schema,
    "options": {
        "temperature": 0,
        "num_ctx": 4096,
        "num_predict": 1200,
        "seed": 42
    }
}

print("Pipeline:", run["id"])
print("Candidates:", len(candidates))
print("Model:", MODEL)
print("Starting AI analysis...", flush=True)

started = time.monotonic()

with requests.Session() as session:

    session.trust_env = False

    response = session.post(
        URL,
        json=payload,
        timeout=(5, 300),
        allow_redirects=False
    )

    response.raise_for_status()

    result = response.json()

elapsed = time.monotonic() - started

print("\n===== RAW RESPONSE =====")
print(result["response"])

print("\n===== PERFORMANCE =====")
print("Elapsed seconds:", round(elapsed, 2))
print("Input tokens:", result.get("prompt_eval_count"))
print("Output tokens:", result.get("eval_count"))
print("Done reason:", result.get("done_reason"))

duration = result.get("eval_duration", 0)

if duration > 0:
    print(
        "Tokens/sec:",
        round(
            result["eval_count"] / (duration / 1e9),
            2
        )
    )

output = json.loads(result["response"])

decisions = output["decisions"]

expected = {
    stock["symbol"]
    for stock in candidates
}

actual = [
    row["symbol"]
    for row in decisions
]

assert len(actual) == len(expected), "Count mismatch"
assert set(actual) == expected, "Symbol mismatch"

buy_count = 0

for row in decisions:

    assert row["decision"] in {
        "BUY", "WAIT", "SKIP"
    }

    assert type(row["confidence"]) is int
    assert 0 <= row["confidence"] <= 100

    assert isinstance(row["reason"], str)
    assert 0 < len(row["reason"]) <= 30

    if row["decision"] == "BUY":
        buy_count += 1

assert buy_count <= 2, "Too many BUY decisions"

print("\n===== AI DECISIONS =====")

for row in decisions:

    print(
        row["symbol"],
        row["decision"],
        row["confidence"],
        row["reason"]
    )

print("\nBUY:", buy_count)
print("VALIDATION PASSED")
print("Historical analysis only. No orders.")
