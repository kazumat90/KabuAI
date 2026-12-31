from decimal import Decimal

from paper_risk_snapshot import (
    get_account_snapshot
)

from paper_portfolio_risk import (
    calculate_portfolio_risk
)

from paper_database import (
    to_minor,
    from_minor
)


def build_risk_context(snapshot):

    if snapshot["mode"] != "PAPER":
        raise ValueError("PAPER account required")

    if snapshot["order_allowed"] is not False:
        raise ValueError("Order permission violation")

    equity = Decimal(str(snapshot["book_equity"]))

    cash = Decimal(str(snapshot["available_cash"]))

    exposure = Decimal(
        str(snapshot["committed_exposure"])
    )

    loss = Decimal(
        str(snapshot["daily_realized_loss"])
    )

    positions = snapshot["occupied_symbol_count"]

    for value in (equity, cash, exposure, loss):

        if not value.is_finite() or value < 0:
            raise ValueError("Invalid account amount")

    if type(positions) is not int or positions < 0:
        raise ValueError("Invalid position count")

    reasons = []

    if (
        snapshot["risk_ready"] is not True
        or positions != 0
        or snapshot["position_count"] != 0
        or snapshot["pending_buy_count"] != 0
        or snapshot["reserved_cash"] != 0
        or exposure != 0
    ):

        reasons.append(
            "Existing exposure requires market valuation"
        )

    elif equity <= 0:

        reasons.append("No positive equity")

    else:

        if cash != equity:
            raise ValueError("Flat account equity mismatch")

        result = calculate_portfolio_risk(
            cash_balance=to_minor(cash),
            reserved_cash=0,
            daily_realized_loss=to_minor(loss),
            positions=[],
            pending_orders=[]
        )

        reasons.extend(
            result["blocking_reasons"]
        )

    return {
        "equity": float(equity),
        "available_cash": float(cash),
        "current_exposure": float(exposure),
        "daily_risk_used": float(loss),
        "position_count": positions,
        "eligible": not reasons,
        "blocking_reasons": reasons,
        "snapshot_at": snapshot["snapshot_at"],
        "order_allowed": False
    }


def get_market_risk_context():

    snapshot = get_account_snapshot()

    return build_risk_context(snapshot)
