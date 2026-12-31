import json

from database import connect_db, now
from config import Config
from paper_config import PaperConfig as C

from paper_database import (
    to_minor,
    from_minor,
    verify_account
)

from paper_order_database import init_order_db
from pipeline_lock import exclusive_operation

from risk_config import RiskConfig
from market_calendar import japan_time, is_morning_window
from market_validator import validate_age


class PaperOrderError(Exception):
    pass


def validate_order_source(conn, risk_run_id):

    if (
        C.MODE != "PAPER"
        or Config.TRADING_MODE != "PAPER"
    ):

        raise PaperOrderError(
            "PAPER mode required"
        )

    current = japan_time()

    if not is_morning_window(current):

        raise PaperOrderError(
            "Outside order planning window"
        )

    run = conn.execute("""
        SELECT *
        FROM risk_runs
        ORDER BY id DESC
        LIMIT 1
    """).fetchone()

    if (
        run is None
        or run["id"] != risk_run_id
        or run["status"] != "SUCCESS"
        or run["mode"] != "MARKET"
    ):

        raise PaperOrderError(
            "Latest successful MARKET risk run required"
        )

    ai = conn.execute("""
        SELECT *
        FROM ai_runs
        ORDER BY id DESC
        LIMIT 1
    """).fetchone()

    pipeline = conn.execute("""
        SELECT *
        FROM pipeline_runs
        ORDER BY id DESC
        LIMIT 1
    """).fetchone()

    if (
        ai is None
        or pipeline is None
        or ai["status"] != "SUCCESS"
        or pipeline["status"] != "SUCCESS"
        or ai["id"] != run["ai_run_id"]
        or pipeline["id"] != run["pipeline_id"]
        or ai["pipeline_id"] != pipeline["id"]
    ):

        raise PaperOrderError(
            "Source mismatch"
        )

    validate_age(
        run["finished_at"],
        current,
        RiskConfig.MAX_QUOTE_AGE_SECONDS
    )

    validate_age(
        ai["finished_at"],
        current,
        RiskConfig.MAX_AI_AGE_SECONDS
    )

    source = json.loads(pipeline["result_json"])

    if source.get("execution_mode") != "LIVE":

        raise PaperOrderError(
            "LIVE pipeline required"
        )

    result = json.loads(run["result_json"])

    if (
        result.get("order_allowed") is not False
        or result.get("mode") != "MARKET"
        or result.get("risk_run_id") != risk_run_id
        or result.get("ai_run_id") != ai["id"]
        or result.get("pipeline_id") != pipeline["id"]
    ):

        raise PaperOrderError(
            "Invalid risk result"
        )

    return run, current


def validate_item(row, current):

    item = json.loads(row["result_json"])

    if (
        row["status"] != "APPROVED"
        or item.get("status") != "APPROVED"
        or item.get("mode") != "PAPER_MARKET_PLAN"
        or item.get("order_allowed") is not False
        or item.get("symbol") != row["symbol"]
    ):

        raise PaperOrderError(
            "Invalid risk item"
        )

    market = item.get("market")

    if not isinstance(market, dict):

        raise PaperOrderError(
            "Missing market evidence"
        )

    validate_age(
        market["checked_at"],
        current,
        RiskConfig.MAX_QUOTE_AGE_SECONDS
    )

    quantity = row["quantity"]
    unit = item.get("trading_unit")

    if (
        type(quantity) is not int
        or quantity <= 0
        or type(unit) is not int
        or unit <= 0
        or quantity % unit != 0
        or item.get("quantity") != quantity
    ):

        raise PaperOrderError(
            "Invalid trading quantity"
        )

    entry = to_minor(row["entry_price"])
    stop = to_minor(row["stop_price"])
    target = to_minor(row["target_price"])

    if not 0 < stop < entry < target:

        raise PaperOrderError(
            "Invalid order prices"
        )

    if (
        entry != to_minor(item["entry_price"])
        or stop != to_minor(item["stop_price"])
        or target != to_minor(item["target_price"])
        or entry != to_minor(market["ask"])
    ):

        raise PaperOrderError(
            "Order price mismatch"
        )

    investment = entry * quantity

    if investment != to_minor(row["investment"]):

        raise PaperOrderError(
            "Investment mismatch"
        )

    return quantity, entry, stop, target, investment


@exclusive_operation
def create_order_plans(risk_run_id, *, enforce_risk=False):

    if type(risk_run_id) is not int or risk_run_id <= 0:

        raise PaperOrderError(
            "Invalid risk run ID"
        )

    init_order_db()

    verify_account()

    with connect_db() as conn:

        conn.execute("BEGIN IMMEDIATE")

        run, current = validate_order_source(
            conn,
            risk_run_id
        )

        account = conn.execute("""
            SELECT *
            FROM paper_accounts
            WHERE id = ?
        """, (C.ACCOUNT_ID,)).fetchone()

        if account is None or account["mode"] != "PAPER":

            raise PaperOrderError(
                "Invalid paper account"
            )

        available = (
            account["cash_balance"]
            - account["reserved_cash"]
        )

        rows = conn.execute("""
            SELECT *
            FROM risk_items
            WHERE risk_run_id = ?
              AND status = 'APPROVED'
            ORDER BY id
        """, (risk_run_id,)).fetchall()

        if len(rows) != run["approved_count"]:

            raise PaperOrderError(
                "Approved count mismatch"
            )

        prepared = []
        total = 0

        for row in rows:

            values = validate_item(row, current)

            total += values[4]

            prepared.append((row, values))

        if total > available:

            raise PaperOrderError(
                "Insufficient available cash"
            )

        if enforce_risk and prepared:

            from paper_order_revalidation import (
                revalidate_orders
            )

            result = revalidate_orders(
                conn,
                [
                    {
                        "symbol": row["symbol"],
                        "quantity": values[0],
                        "entry_price": values[1],
                        "stop_price": values[2]
                    }
                    for row, values in prepared
                ]
            )

            if not result["eligible"]:

                raise PaperOrderError(
                    "; ".join(result["reasons"])
                )

        orders = []

        for row, values in prepared:

            quantity, entry, stop, target, investment = values

            client_id = (
                f"PAPER:{C.ACCOUNT_ID}:"
                f"RISK:{row['id']}:BUY"
            )

            existing = conn.execute("""
                SELECT id
                FROM paper_orders
                WHERE client_order_id = ?
            """, (client_id,)).fetchone()

            if existing is not None:

                raise PaperOrderError(
                    "Duplicate order plan"
                )

            timestamp = now()

            cursor = conn.execute("""
                INSERT INTO paper_orders (
                    account_id,
                    risk_item_id,
                    client_order_id,
                    symbol,
                    symbol_name,
                    side,
                    order_type,
                    quantity,
                    limit_price,
                    stop_price,
                    target_price,
                    status,
                    mode,
                    created_at,
                    updated_at
                )
                VALUES (
                    ?, ?, ?, ?, ?,
                    'BUY', 'LIMIT',
                    ?, ?, ?, ?,
                    'CREATED', 'PAPER', ?, ?
                )
            """, (
                C.ACCOUNT_ID,
                row["id"],
                client_id,
                row["symbol"],
                row["symbol_name"],
                quantity,
                entry,
                stop,
                target,
                timestamp,
                timestamp
            ))

            order_id = cursor.lastrowid

            conn.execute("""
                INSERT INTO paper_order_events (
                    order_id,
                    previous_status,
                    new_status,
                    event_type,
                    created_at,
                    description
                )
                VALUES (
                    ?, NULL, 'CREATED',
                    'PLAN_CREATED', ?, ?
                )
            """, (
                order_id,
                timestamp,
                "Virtual order plan only"
            ))

            orders.append({
                "order_id": order_id,
                "symbol": row["symbol"],
                "name": row["symbol_name"],
                "quantity": quantity,
                "limit_price": from_minor(entry),
                "stop_price": from_minor(stop),
                "target_price": from_minor(target),
                "investment": from_minor(investment),
                "status": "CREATED",
                "order_allowed": False
            })

        return {
            "risk_run_id": risk_run_id,
            "mode": "PAPER",
            "created_count": len(orders),
            "total_planned_investment": from_minor(total),
            "order_allowed": False,
            "orders": orders
        }
