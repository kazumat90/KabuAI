import threading

from database import now
from ai_analyzer import run_ai_analysis
from ai_database import get_latest_ai_run


class AIManagerError(Exception):
    pass


class AIManager:

    def __init__(self):

        self._lock = threading.Lock()

        self._state = {
            "running": False,
            "started_at": None,
            "finished_at": None,
            "ai_run_id": None,
            "error": None
        }

    def start(self):

        with self._lock:

            if self._state["running"]:

                raise AIManagerError(
                    "AI analysis is already running"
                )

            self._state = {
                "running": True,
                "started_at": now(),
                "finished_at": None,
                "ai_run_id": None,
                "error": None
            }

            worker = threading.Thread(
                target=self._worker,
                daemon=True
            )

            try:
                worker.start()

            except Exception:

                self._state["running"] = False
                self._state["finished_at"] = now()
                raise

            return dict(self._state)

    def _worker(self):

        run_id = None
        error = None

        try:

            result = run_ai_analysis()

            run_id = result["ai_run_id"]

        except Exception as exc:

            error = str(exc)

        finally:

            with self._lock:

                self._state.update({
                    "running": False,
                    "finished_at": now(),
                    "ai_run_id": run_id,
                    "error": error
                })

    def status(self):

        with self._lock:

            state = dict(self._state)

        return {
            "worker": state,
            "latest": get_latest_ai_run()
        }


ai_manager = AIManager()
