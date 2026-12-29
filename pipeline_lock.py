import msvcrt

from pathlib import Path
from contextlib import contextmanager


class PipelineBusyError(Exception):
    pass


LOCK_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "pipeline.lock"
)


@contextmanager
def pipeline_lock():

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
                "Pipeline already running"
            ) from None

        try:

            yield

        finally:

            handle.seek(0)

            msvcrt.locking(
                handle.fileno(),
                msvcrt.LK_UNLCK,
                1
            )
