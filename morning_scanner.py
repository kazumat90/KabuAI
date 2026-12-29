from pipeline_lock import exclusive_operation

import threading
import time

from kabu_api import kabu_api, KabuAPIError

from database import (
    init_db,
    start_scan,
    finish_scan,
    save_ranking
)


RANKING_TYPES = {
    1: "値上がり率",
    3: "売買高上位",
    4: "売買代金",
    5: "TICK回数",
    6: "売買高急増",
    7: "売買代金急増"
}


class MorningScanner:

    def __init__(self):

        self._lock = threading.Lock()

    @exclusive_operation
    def run(self, exchange="T"):

        if not self._lock.acquire(blocking=False):
            raise KabuAPIError(
                "スキャンは既に実行中です"
            )

        scan_id = None
        stocks = {}
        ranking_counts = {}

        try:

            init_db()

            scan_id = start_scan()

            kabu_api.authenticate()

            for ranking_type, ranking_name in RANKING_TYPES.items():

                print(
                    f"[SCAN] {ranking_name}",
                    flush=True
                )

                data = kabu_api.get_ranking(
                    ranking_type,
                    exchange
                )

                rows = data["Ranking"]

                save_ranking(
                    scan_id,
                    ranking_type,
                    exchange,
                    rows
                )

                ranking_counts[ranking_name] = len(rows)

                for row in rows:

                    symbol = str(
                        row.get("Symbol") or ""
                    ).strip()

                    if not symbol:
                        continue

                    exchange_name = str(
                        row.get("ExchangeName") or ""
                    )

                    key = (symbol, exchange_name)

                    if key not in stocks:

                        stocks[key] = {
                            "symbol": symbol,
                            "name": row.get("SymbolName"),
                            "exchange": exchange_name,
                            "current_price": row.get("CurrentPrice"),
                            "rankings": {},
                            "appearance_count": 0
                        }

                    stock = stocks[key]

                    stock["rankings"][ranking_name] = (
                        row.get("No")
                    )

                    stock["appearance_count"] = len(
                        stock["rankings"]
                    )

                time.sleep(0.5)

            results = sorted(
                stocks.values(),
                key=lambda stock: (
                    -stock["appearance_count"],
                    stock["symbol"],
                    stock["exchange"]
                )
            )

            status = (
                "SUCCESS" if results else "EMPTY"
            )

            finish_scan(
                scan_id,
                status,
                len(results)
            )

            return {
                "success": True,
                "status": status,
                "scan_id": scan_id,
                "stock_count": len(results),
                "ranking_counts": ranking_counts,
                "stocks": results
            }

        except Exception as error:

            if scan_id is not None:

                finish_scan(
                    scan_id,
                    "FAILED",
                    len(stocks),
                    type(error).__name__
                )

            raise

        finally:

            self._lock.release()


morning_scanner = MorningScanner()

