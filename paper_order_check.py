import json

from paper_order_execution import (
    check_order_integrity
)

from paper_database import get_account
from paper_orders import get_orders


if __name__ == "__main__":

    check_order_integrity()

    print(json.dumps({
        "mode": "PAPER",
        "integrity": "PASS",
        "account": get_account(),
        "orders": get_orders(),
        "order_allowed": False
    }, ensure_ascii=False, indent=2))

    print("PAPER ORDER INTEGRITY CHECK PASSED")
