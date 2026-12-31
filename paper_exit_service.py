import uuid

from database import connect_db
from paper_config import PaperConfig as C

from paper_order_execution import (
    require_paper,
    cancel_order
)

from paper_sell_manager import (
    create_sell_order,
    activate_sell_order,
    cancel_sell_order
)

from paper_exit_positions import get_exit_positions
from paper_exit_strategy import evaluate_exit
from paper_board_validation import validate_board
from market_validator import MarketValidationError
from market_calendar import japan_time
from kabu_api import kabu_api
from pipeline_lock import exclusive_operation


def is_exit_window(current=None):

    current = japan_time(current)

    return (
        current.hour * 60 + current.minute >= 920
    )


def cancel_pending_buys(symbol=None):

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT id
            FROM paper_orders
            WHERE account_id = ?
              AND side = 'BUY'
              AND status IN (
                  'CREATED', 'PENDING', 'PARTIAL'
              )
              AND (? IS NULL OR symbol = ?)
        """, (
            C.ACCOUNT_ID,
            symbol,
            symbol
        )).fetchall()

    return [
        cancel_order(row["id"])
        for row in rows
    ]


def get_active_sells(symbol, exchange):

    with connect_db() as conn:

        return [
            dict(row)
            for row in conn.execute("""
                SELECT *
                FROM paper_sell_orders
                WHERE account_id = ?
                  AND symbol = ?
                  AND exchange = ?
                  AND status IN (
                      'CREATED', 'PENDING', 'PARTIAL'
                  )
            """, (
                C.ACCOUNT_ID,
                symbol,
                exchange
            ))
        ]


@exclusive_operation
def run_exit_strategy():

    require_paper()

    end_of_day = is_exit_window()

    cancelled = []

    if end_of_day:
        cancelled.extend(cancel_pending_buys())

    positions = get_exit_positions()

    results = []

    if positions and not end_of_day:
        kabu_api.authenticate()

    for position in positions:

        symbol = position["symbol"]
        exchange = position["exchange"]

        price = None

        if not end_of_day:

            try:

                board = kabu_api.get_board(
                    symbol, exchange
                )

                validate_board(symbol, board)

                price = board["Buy1"]["Price"]

            except MarketValidationError:

                continue

        decision = evaluate_exit(
            current_price=price,
            stop_price=position["stop_price"],
            target_price=position["target_price"],
            end_of_day=end_of_day
        )

        if not decision["exit"]:
            continue

        cancelled.extend(
            cancel_pending_buys(symbol)
        )

        existing = get_active_sells(
            symbol, exchange
        )

        if existing:

            if decision["reason"] in (
                "STOP_LOSS", "END_OF_DAY"
            ):

                for order in existing:

                    if order["order_type"] == "LIMIT":

                        cancel_sell_order(
                            order["id"],
                            market_paper=True
                        )

                existing = get_active_sells(
                    symbol, exchange
                )

            if existing:

                for order in existing:

                    if order["status"] == "CREATED":

                        results.append(
                            activate_sell_order(
                                order["id"],
                                market_paper=True
                            )
                        )

                continue

        client_id = (
            "PAPER:SELL:"
            + uuid.uuid4().hex
        )

        order = create_sell_order(
            symbol=symbol,
            quantity=position["quantity"],
            client_order_id=client_id,
            order_type="MARKET",
            reason=decision["reason"],
            exchange=exchange,
            market_paper=True
        )

        activated = activate_sell_order(
            order["sell_order_id"],
            market_paper=True
        )

        activated["reason"] = decision["reason"]

        results.append(activated)

    return {
        "mode": "PAPER",
        "end_of_day": end_of_day,
        "cancelled_buys": cancelled,
        "sell_orders": results,
        "order_allowed": False
    }
