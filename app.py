from flask import Flask, render_template, jsonify, request
from datetime import datetime
from config import Config
from kabu_api import kabu_api, KabuAPIError
import time

app = Flask(__name__)
START_TIME = time.monotonic()


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def status():
    latest = get_latest_scan()
    return jsonify({
        "server": "online",
        "mode": Config.TRADING_MODE,
        "api_connected": kabu_api.authenticated,
        "token_cached": kabu_api.authenticated,
        "stock_count": latest["stock_count"] if latest and latest["status"] == "SUCCESS" else 0,
        "candidate_count": 0,
        "last_scan": latest["finished_at"] if latest and latest["status"] in ("SUCCESS", "EMPTY") else None,
        "uptime": int(time.monotonic() - START_TIME),
        "server_time": datetime.now().astimezone().isoformat()
    })


@app.get("/api/settings")
def settings():
    return jsonify({
        "base_url": Config.KABU_API_BASE_URL,
        "password_configured": bool(Config.KABU_API_PASSWORD),
        "timeout": Config.KABU_API_TIMEOUT,
        "api_enabled": Config.KABU_API_ENABLED,
        "trading_mode": Config.TRADING_MODE
    })


@app.post("/api/connect")
def connect():

    if request.host != "127.0.0.1:8000":
        return jsonify({
            "success": False,
            "message": "許可されていないホストです"
        }), 403

    if request.headers.get("Origin") != "http://127.0.0.1:8000":
        return jsonify({
            "success": False,
            "message": "許可されていないリクエストです"
        }), 403

    if not Config.KABU_API_ENABLED:
        return jsonify({
            "success": False,
            "message": "API通信が無効です"
        }), 403

    try:
        already_authenticated = kabu_api.authenticated

        kabu_api.authenticate()

        return jsonify({
            "success": True,
            "message": (
                "認証トークン保持済み"
                if already_authenticated
                else "API認証に成功しました"
            )
        })

    except KabuAPIError as e:
        return jsonify({
            "success": False,
            "message": str(e)
        }), 502


@app.get("/api/ranking")
def ranking():

    if request.host != "127.0.0.1:8000":
        return jsonify({
            "success": False,
            "message": "許可されていないホストです"
        }), 403

    try:
        ranking_type = int(request.args.get("type", "1"))
    except ValueError:
        return jsonify({
            "success": False,
            "message": "ランキング種別が不正です"
        }), 400

    exchange = request.args.get("exchange", "T")

    try:
        data = kabu_api.get_ranking(
            ranking_type,
            exchange
        )

        rows = data["Ranking"]

        return jsonify({
            "success": True,
            "type": ranking_type,
            "exchange": exchange,
            "count": len(rows),
            "fetched_at": datetime.now().astimezone().isoformat(),
            "ranking": rows
        })

    except KabuAPIError as e:
        return jsonify({
            "success": False,
            "message": str(e)
        }), 502


from morning_scanner import morning_scanner
from database import init_db, get_latest_scan

init_db()


@app.post("/api/scan")
def run_scan():

    if request.host != "127.0.0.1:8000":
        return jsonify({
            "success": False,
            "message": "許可されていないホストです"
        }), 403

    if request.headers.get("Origin") != "http://127.0.0.1:8000":
        return jsonify({
            "success": False,
            "message": "許可されていないリクエストです"
        }), 403

    if not Config.KABU_API_ENABLED:
        return jsonify({
            "success": False,
            "message": "API通信が無効です"
        }), 403

    try:

        result = morning_scanner.run("T")

        return jsonify(result)

    except KabuAPIError as e:

        return jsonify({
            "success": False,
            "message": str(e)
        }), 502

    except PipelineBusyError:
        raise

    except Exception:

        app.logger.exception("Scanner failed")

        return jsonify({
            "success": False,
            "message": "スキャン処理に失敗しました"
        }), 500


@app.get("/api/scan/latest")
def latest_scan():

    return jsonify({
        "success": True,
        "scan": get_latest_scan()
    })



from math import isfinite
from stock_database import (
    init_stock_db,
    get_analyzed_stocks
)
from stock_filter import filter_stocks

init_stock_db()


@app.get("/api/analysis")
def analysis():

    if request.host != "127.0.0.1:8000":
        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    try:

        budget = float(
            request.args.get("budget", "500000")
        )

        min_price = float(
            request.args.get("min_price", "100")
        )

        max_spread = float(
            request.args.get("max_spread", "0.5")
        )

        if not all(
            isfinite(v)
            for v in (budget, min_price, max_spread)
        ):
            raise ValueError()

        if not 0 < budget <= 100000000:
            raise ValueError()

        if not 0 <= min_price <= 10000000:
            raise ValueError()

        if not 0 <= max_spread <= 100:
            raise ValueError()

    except ValueError:

        return jsonify({
            "success": False,
            "message": "フィルター設定が不正です"
        }), 400

    require_vwap = (
        request.args.get("require_vwap", "true")
        == "true"
    )

    exclude_etf = (
        request.args.get("exclude_etf", "true")
        == "true"
    )

    scan = get_latest_scan()

    stocks = []

    if scan and scan["status"] == "SUCCESS":

        stocks = get_analyzed_stocks(scan["id"])

    results = filter_stocks(
        stocks,
        budget=budget,
        min_price=min_price,
        max_spread=max_spread,
        require_vwap=require_vwap,
        exclude_etf=exclude_etf
    )

    passed = sum(
        stock["passed"]
        for stock in results
    )

    return jsonify({
        "success": True,
        "scan_id": scan["id"] if scan else None,
        "total": len(results),
        "passed": passed,
        "excluded": len(results) - passed,
        "stocks": results
    })



from candidate_selector import select_candidates
from history_database import init_history_db

init_history_db()


@app.get("/api/candidates")
def candidates():

    if request.host != "127.0.0.1:8000":
        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    try:

        result = select_candidates(
            limit=int(
                request.args.get("limit", "10")
            ),
            min_score=float(
                request.args.get("min_score", "55")
            ),
            budget=float(
                request.args.get("budget", "500000")
            )
        )

        return jsonify({
            "success": True,
            **result
        })

    except ValueError as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 400



from pipeline_lock import PipelineBusyError


@app.errorhandler(PipelineBusyError)
def handle_pipeline_busy(error):

    return jsonify({
        "success": False,
        "message": "別のデータ取得・分析処理が実行中です"
    }), 409



from pipeline_manager import (
    pipeline_manager,
    PipelineManagerError
)

from pipeline_database import (
    init_pipeline_db,
    get_latest_pipeline
)

from market_calendar import get_market_status

init_pipeline_db()

GUI_LIVE_ENABLED = False


@app.post("/api/pipeline/start")
def start_pipeline_api():

    if request.host != "127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    if request.headers.get("Origin") != \
            "http://127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid origin"
        }), 403

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        return jsonify({
            "success": False,
            "message": "Invalid request"
        }), 400

    mode = data.get("mode")

    if mode not in ("REVIEW", "LIVE"):

        return jsonify({
            "success": False,
            "message": "Invalid mode"
        }), 400

    if mode == "LIVE" and not GUI_LIVE_ENABLED:

        return jsonify({
            "success": False,
            "message": "LIVE execution is disabled"
        }), 403

    try:

        state = pipeline_manager.start(mode)

        return jsonify({
            "success": True,
            "worker": state
        }), 202

    except PipelineManagerError as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 409


@app.get("/api/pipeline/status")
def pipeline_status_api():

    return jsonify({
        "success": True,
        "live_enabled": GUI_LIVE_ENABLED,
        **pipeline_manager.status()
    })


@app.get("/api/pipeline/latest")
def latest_pipeline_api():

    return jsonify({
        "success": True,
        "pipeline": get_latest_pipeline()
    })


@app.get("/api/market/status")
def market_status_api():

    return jsonify({
        "success": True,
        **get_market_status()
    })



from ai_manager import ai_manager, AIManagerError
from ai_database import init_ai_db, get_latest_ai_run

init_ai_db()


@app.post("/api/ai/start")
def start_ai_api():

    if request.host != "127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    if request.headers.get("Origin") != \
            "http://127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid origin"
        }), 403

    try:

        state = ai_manager.start()

        return jsonify({
            "success": True,
            "worker": state
        }), 202

    except AIManagerError as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 409


@app.get("/api/ai/status")
def ai_status_api():

    if request.host != "127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    pipeline = get_latest_pipeline()

    return jsonify({
        "success": True,
        "latest_pipeline_id": (
            pipeline["id"] if pipeline else None
        ),
        "latest_pipeline_status": (
            pipeline["status"] if pipeline else None
        ),
        **ai_manager.status()
    })


@app.get("/api/ai/latest")
def latest_ai_api():

    if request.host != "127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    return jsonify({
        "success": True,
        "ai_run": get_latest_ai_run()
    })


from risk_database import (
    init_risk_db,
    get_latest_risk_run
)

from risk_executor import get_settings
from database import connect_db

init_risk_db()


@app.get("/api/risk/latest")
def latest_risk_api():

    if request.host != "127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    risk = get_latest_risk_run()
    ai = get_latest_ai_run()
    pipeline = get_latest_pipeline()

    return jsonify({
        "success": True,
        "risk_run": risk,
        "latest_ai_run_id": (
            ai["id"] if ai else None
        ),
        "latest_ai_status": (
            ai["status"] if ai else None
        ),
        "latest_pipeline_id": (
            pipeline["id"] if pipeline else None
        ),
        "latest_pipeline_status": (
            pipeline["status"] if pipeline else None
        )
    })


@app.get("/api/risk/settings")
def risk_settings_api():

    if request.host != "127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    return jsonify({
        "success": True,
        "settings": get_settings()
    })


@app.get("/api/risk/history")
def risk_history_api():

    if request.host != "127.0.0.1:8000":

        return jsonify({
            "success": False,
            "message": "Invalid host"
        }), 403

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT
                id,
                pipeline_id,
                ai_run_id,
                mode,
                started_at,
                finished_at,
                status,
                approved_count,
                rejected_count,
                total_investment,
                total_estimated_risk
            FROM risk_runs
            ORDER BY id DESC
            LIMIT 20
        """).fetchall()

    return jsonify({
        "success": True,
        "runs": [dict(row) for row in rows]
    })


from paper_dashboard import get_paper_dashboard


@app.get("/paper")
def paper_page():

    return render_template("paper.html")


@app.get("/api/paper/dashboard")
def paper_dashboard_api():

    try:

        return jsonify(
            get_paper_dashboard()
        )

    except Exception:

        app.logger.exception("Paper dashboard failed")

        return jsonify({
            "success": False,
            "message": "仮想口座情報の取得に失敗しました"
        }), 500


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=8000,
        debug=False
    )
