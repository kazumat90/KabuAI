import msvcrt
import threading

from pathlib import Path
from contextlib import contextmanager
from functools import wraps


class PipelineBusyError(Exception):
    pass


LOCK_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "pipeline.lock"
)

_local = threading.local()
_thread_lock = threading.Lock()


@contextmanager
def pipeline_lock():

    depth = getattr(_local, "depth", 0)

    if depth > 0:

        _local.depth = depth + 1

        try:
            yield
        finally:
            _local.depth -= 1

        return

    if not _thread_lock.acquire(blocking=False):

        raise PipelineBusyError(
            "Another operation is running"
        )

    try:

        LOCK_PATH.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        with open(LOCK_PATH, "a+b") as handle:

            handle.seek(0, 2)

            if handle.tell() == 0:

                handle.write(b"0")
                handle.flush()

            handle.seek(0)

            try:

                msvcrt.locking(
                    handle.fileno(),
                    msvcrt.LK_NBLCK,
                    1
                )

            except OSError:

                raise PipelineBusyError(
                    "Another process is running"
                ) from None

            _local.depth = 1

            try:

                yield

            finally:

                _local.depth = 0

                handle.seek(0)

                msvcrt.locking(
                    handle.fileno(),
                    msvcrt.LK_UNLCK,
                    1
                )

    finally:

        _thread_lock.release()


def exclusive_operation(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        with pipeline_lock():

            return function(*args, **kwargs)

    return wrapper
