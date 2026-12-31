from datetime import datetime
from zoneinfo import ZoneInfo

from database import connect_db
from paper_config import PaperConfig as C
from paper_database import from_minor

from paper_order_execution import (
    require_paper,
    load_account
)

from paper_portfolio_integrity import verify_portfolio


JST = ZoneInfo("Asia/Tokyo")


class AccountRiskError(Exception):
    pass


def normalize_time(value):

    if isinstance(value, str):
        value = datetime.fromisoformat(value)

    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise AccountRiskError(
            "Timezone-aware timestamp required"
        )

    return value.astimezone(JST)


def build_account_snapshot(conn, current=None):

    require_paper()

    if not conn.in_transaction:
        raise AccountRiskError(
            "Active transaction required"
        )

    current = normalize_time(
        current if current is not None
        else datetime.now(JST)
    )

    verify_portfolio(conn)

    account = load_account(conn)

    positions = conn.execute("""
        SELECT *
        FROM paper_positions
        WHERE account_id = ?
          AND quantity > 0
        ORDER BY symbol, exchange
    """, (C.ACCOUNT_ID,)).fetchall()

    pending = conn.execute("""
        SELECT *
        FROM paper_orders
        WHERE account_id = ?
          AND side = 'BUY'
          AND status IN ('PENDING', 'PARTIAL')
        ORDER BY id
    """, (C.ACCOUNT_ID,)).fetchall()

    acquisition_cost = sum(
        row["acquisition_cost"]
        for row in positions
    )

    reserved_cash = sum(
        row["reserved_cash"]
        for row in pending
    )

    if reserved_cash != account["reserved_cash"]:
        raise AccountRiskError(
            "Reserved cash mismatch"
        )

    occupied_symbols = {
        (row["symbol"], row["exchange"])
        for row in positions
    }

    occupied_symbols.update(
        (row["symbol"], row["exchange"])
        for row in pending
    )

    daily_pnl = 0
    daily_loss = 0
    daily_profit = 0
    daily_sell_count = 0

    fills = conn.execute("""
        SELECT f.realized_pnl, f.executed_at
        FROM paper_sell_fills AS f
        JOIN paper_sell_orders AS o
            ON o.id = f.sell_order_id
        WHERE o.account_id = ?
        ORDER BY f.id
    """, (C.ACCOUNT_ID,)).fetchall()

    for fill in fills:

        executed_at = normalize_time(
            fill["executed_at"]
        )

        if executed_at > current:
            raise AccountRiskError(
                "Future sell fill timestamp"
            )

        if executed_at.date() != current.date():
            continue

        pnl = fill["realized_pnl"]

        daily_pnl += pnl
        daily_profit += max(0, pnl)
        daily_loss += max(0, -pnl)
        daily_sell_count += 1

    cash = account["cash_balance"]

    available = cash - reserved_cash

    book_equity = cash + acquisition_cost

    committed_exposure = (
        acquisition_cost + reserved_cash
    )

    if available < 0:
        raise AccountRiskError(
            "Negative available cash"
        )

    if book_equity != (
        account["initial_capital"]
        + account["realized_pnl"]
    ):
        raise AccountRiskError(
            "Book equity conservation failed"
        )

    return {
        "mode": "PAPER",
        "account_id": C.ACCOUNT_ID,
        "snapshot_at": current.isoformat(),
        "trading_date": current.date().isoformat(),

        "initial_capital": from_minor(
            account["initial_capital"]
        ),

        "cash_balance": from_minor(cash),

        "reserved_cash": from_minor(
            reserved_cash
        ),

        "available_cash": from_minor(
            available
        ),

        "acquisition_cost": from_minor(
            acquisition_cost
        ),

        "book_equity": from_minor(
            book_equity
        ),

        "market_equity": None,

        "committed_exposure": from_minor(
            committed_exposure
        ),

        "realized_pnl": from_minor(
            account["realized_pnl"]
        ),

        "daily_realized_pnl": from_minor(
            daily_pnl
        ),

        "daily_realized_loss": from_minor(
            daily_loss
        ),

        "daily_realized_profit": from_minor(
            daily_profit
        ),

        "daily_sell_fill_count": daily_sell_count,

        "position_count": len(positions),

        "pending_buy_count": len(pending),

        "occupied_symbol_count": len(
            occupied_symbols
        ),

        "occupied_symbols": [
            {
                "symbol": symbol,
                "exchange": exchange
            }
            for symbol, exchange
            in sorted(occupied_symbols)
        ],

        "open_position_risk": None,

        "pending_order_risk": None,

        "risk_ready": (
            not positions
            and not pending
            and book_equity > 0
        ),

        "order_allowed": False
    }


def get_account_snapshot(current=None):

    with connect_db() as conn:

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        return build_account_snapshot(
            conn,
            current
        )
