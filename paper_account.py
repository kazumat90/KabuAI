import argparse
import json

from paper_database import (
    initialize_account,
    get_account,
    get_ledger,
    verify_account
)


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--initialize",
        action="store_true"
    )

    args = parser.parse_args()

    if args.initialize:

        created = initialize_account()

        print(
            "Account created"
            if created
            else "Account already exists"
        )

    verify_account()

    print(json.dumps({
        "account": get_account(),
        "ledger": get_ledger(20),
        "integrity": "PASS",
        "order_allowed": False
    }, ensure_ascii=False, indent=2))

    print("PAPER ACCOUNT CHECK PASSED")
