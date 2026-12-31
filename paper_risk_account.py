import json

from paper_risk_snapshot import (
    get_account_snapshot
)


def main():

    result = get_account_snapshot()

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        allow_nan=False
    ))

    print("PAPER RISK SNAPSHOT PASSED")


if __name__ == "__main__":

    main()
