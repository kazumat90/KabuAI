import threading

from datetime import datetime

from morning_pipeline import morning_pipeline
from live_pipeline import run_live

from pipeline_lock import pipeline_lock
from pipeline_database import (
    init_pipeline_db,
    get_latest_pipeline
)


class PipelineManagerError(Exception):
    pass


class PipelineManager:

    def __init__(self):

        self._lock = threading.Lock()

        self._state = {
            "running": False,
            "mode": None,
            "started_at": None,
            "finished_at": None,
            "pipeline_id": None,
            "error": None
        }


    def start(self, mode):

        if mode not in {"REVIEW", "LIVE"}:

            raise ValueError("Invalid mode")

        with self._lock:

            if self._state["running"]:

                raise PipelineManagerError(
                    "Pipeline already running"
                )

            self._state = {
                "running": True,
                "mode": mode,
                "started_at": datetime.now()
                    .astimezone().isoformat(),
                "finished_at": None,
                "pipeline_id": None,
                "error": None
            }

            thread = threading.Thread(
                target=self._worker,
                args=(mode,),
                name="MorningPipeline",
                daemon=True
            )

            try:

                thread.start()

            except Exception:

                self._state["running"] = False
                self._state["error"] = "Worker start failed"

                raise

            return dict(self._state)


    def _worker(self, mode):

        error = None
        pipeline_id = None

        try:

            with pipeline_lock():

                if mode == "REVIEW":

                    result = morning_pipeline.run_review()

                else:

                    result = run_live()

                pipeline_id = result["id"]

        except Exception as exc:

            error = str(exc) or type(exc).__name__

        finally:

            with self._lock:

                self._state.update({
                    "running": False,
                    "finished_at": datetime.now()
                        .astimezone().isoformat(),
                    "pipeline_id": pipeline_id,
                    "error": error
                })


    def status(self):

        with self._lock:

            state = dict(self._state)

        init_pipeline_db()

        latest = get_latest_pipeline()

        return {
            "worker": state,
            "latest": latest
        }


pipeline_manager = PipelineManager()
