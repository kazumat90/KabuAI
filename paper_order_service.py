from paper_order_manager import create_order_plans
from paper_order_execution import activate_order
from pipeline_lock import exclusive_operation


@exclusive_operation
def submit_paper_orders(risk_run_id):

    plan = create_order_plans(
        risk_run_id,
        enforce_risk=True
    )

    results = []

    for order in plan["orders"]:

        result = activate_order(
            order["order_id"],
            enforce_risk=True
        )

        results.append(result)

    return {
        "mode": "PAPER",
        "risk_run_id": risk_run_id,
        "created_count": len(results),
        "pending_count": sum(
            row["status"] == "PENDING"
            for row in results
        ),
        "rejected_count": sum(
            row["status"] == "REJECTED"
            for row in results
        ),
        "orders": results,
        "order_allowed": False
    }
