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


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=8000,
        debug=False
    )



