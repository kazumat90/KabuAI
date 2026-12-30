import json

from ai_database import get_latest_ai_run
from pipeline_database import get_latest_pipeline
from risk_manager import evaluate_trade
from risk_config import RiskConfig


ai = get_latest_ai_run()

pipeline = get_latest_pipeline()

if not ai or ai["status"] != "SUCCESS":

    raise SystemExit("No successful AI analysis")

if not pipeline or pipeline["status"] != "SUCCESS":

    raise SystemExit("No successful pipeline")

if ai["pipeline_id"] != pipeline["id"]:

    raise SystemExit("Pipeline ID mismatch")

stocks = {
    row["symbol"]: row
    for row in pipeline["result"]["candidates"]
}

equity = RiskConfig.INITIAL_CAPITAL

cash = equity

exposure = 0

daily_risk = 0

positions = 0

results = []

print("AI Run ID:", ai["id"])
print("Pipeline ID:", pipeline["id"])
print("Initial capital:", equity)

for decision in ai["result"]["decisions"]:

    if decision["decision"] != "BUY":

        continue

    stock = stocks[decision["symbol"]]

    result = evaluate_trade(
        stock=stock,
        decision=decision,
        equity=equity,
        available_cash=cash,
        current_exposure=exposure,
        daily_risk_used=daily_risk,
        position_count=positions
    )

    results.append(result)

    if result["status"] == "APPROVED":

        cash -= result["investment"]

        exposure += result["investment"]

        daily_risk += result["estimated_loss"]

        positions += 1

    assert result["order_allowed"] is False

print()
print("===== RISK RESULTS =====")

print(json.dumps(
    results,
    ensure_ascii=False,
    indent=2,
    allow_nan=False
))

print()
print("Approved positions:", positions)
print("Total investment:", exposure)
print("Remaining cash:", cash)
print("Total estimated risk:", daily_risk)
print("Historical review only. No orders.")
