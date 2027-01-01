from paper_valuation_database import save_valuation
from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor
from paper_board_sell import execute_board_sell
from paper_board_validation import (
    is_market_open,
    validate_board
)
from paper_position_valuation import value_position
from paper_sell_database import init_sell_db
from market_validator import MarketValidationError
from kabu_api import kabu_api
from pipeline_lock import exclusive_operation


@exclusive_operation
def monitor_positions_once():

    if not is_market_open():

        return {
            "status": "MARKET_CLOSED",
            "positions": [],
            "fills": [],
            "order_allowed": False
        }

    init_sell_db()

    with connect_db() as conn:

        orders = [
            dict(row)
            for row in conn.execute("""
                SELECT *
                FROM paper_sell_orders
                WHERE account_id = ?
                  AND status IN ('PENDING', 'PARTIAL')
                ORDER BY id
            """, (C.ACCOUNT_ID,))
        ]

        positions = [
            dict(row)
            for row in conn.execute("""
                SELECT *
                FROM paper_positions
                WHERE account_id = ?
                  AND quantity > 0
            """, (C.ACCOUNT_ID,))
        ]

    if not orders and not positions:

        save_valuation([])

        return {
            "status": "NO_POSITIONS",
            "positions": [],
            "fills": [],
            "order_allowed": False
        }

    kabu_api.authenticate()

    boards = {}
    fills = []
    valuations = []
    errors = []

    def get_board(symbol, exchange):

        key = (symbol, exchange)

        if key not in boards:
            boards[key] = kabu_api.get_board(
                symbol, exchange
            )

        return boards[key]

    for order in orders:

        try:

            board = get_board(
                order["symbol"],
                order["exchange"]
            )

            result = execute_board_sell(
                order["id"], board
            )

            if result["matched"]:
                fills.append(result)

        except MarketValidationError as error:

            errors.append(str(error))

    with connect_db() as conn:

        positions = [
            dict(row)
            for row in conn.execute("""
                SELECT *
                FROM paper_positions
                WHERE account_id = ?
                  AND quantity > 0
            """, (C.ACCOUNT_ID,))
        ]

    for position in positions:

        try:

            board = get_board(
                position["symbol"],
                position["exchange"]
            )

            validate_board(
                position["symbol"],
                board
            )

            position["acquisition_cost"] = from_minor(
                position["acquisition_cost"]
            )

            valuations.append(
                value_position(position, board)
            )

        except MarketValidationError as error:

            valuations.append({
                "symbol": position["symbol"],
                "valuation_ready": False,
                "market_value": None,
                "unrealized_pnl": None
            })

            errors.append(str(error))

    save_valuation(valuations)

    ready = all(
        row["valuation_ready"]
        for row in valuations
    )

    return {
        "status": "SUCCESS",
        "positions": valuations,
        "fills": fills,
        "errors": errors,
        "valuation_ready": ready,
        "total_market_value": (
            sum(row["market_value"] for row in valuations)
            if ready else None
        ),
        "total_unrealized_pnl": (
            sum(row["unrealized_pnl"] for row in valuations)
            if ready else None
        ),
        "order_allowed": False
    }
