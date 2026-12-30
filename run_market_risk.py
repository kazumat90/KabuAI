import argparse
import json

from risk_executor import run_risk_market


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--ai-run-id",
        type=int,
        required=True
    )

    parser.add_argument(
        "--execute",
        action="store_true"
    )

    args = parser.parse_args()

    if not args.execute:

        print("Execution not authorized")
        print("No API communication")

        raise SystemExit(0)

    if args.ai_run_id <= 0:

        parser.error("Invalid AI Run ID")

    result = run_risk_market(
        args.ai_run_id
    )

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        allow_nan=False
    ))

    print("PAPER market plan only. No orders.")
