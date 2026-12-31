from database import connect_db

from paper_order_execution import (
    require_paper,
    verify_cash_ledger,
    verify_reservations
)

from paper_trade_replay import replay_trades


class PortfolioIntegrityError(Exception):
    pass


def verify_portfolio(conn):

    verify_cash_ledger(conn)
    verify_reservations(conn)

    return replay_trades(conn)


def check_portfolio_integrity():

    require_paper()

    with connect_db() as conn:

        conn.execute("BEGIN")

        return verify_portfolio(conn)
