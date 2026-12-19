"""Background worker-thread job executor dispatching results to main thread."""

from __future__ import annotations

import queue
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

import plyunit

__all__ = ("JobService",)

R = TypeVar("R")

_DEFAULT_WORKERS = 4


class JobService(plyunit.ServiceUnit):
    """Run heavy CPU/IO tasks in worker threads; deliver callbacks on ``pump()``."""

    def __init__(self, *, max_workers: int = _DEFAULT_WORKERS) -> None:
        super().__init__("JobService", tags={"service", "jobs"})
        self._pool = ThreadPoolExecutor(max_workers=max(1, max_workers))
        self._done: queue.Queue[Callable[[], None]] = queue.Queue()
        self._shutdown = False

    def submit(
        self,
        work: Callable[[], R],
        on_done: Callable[[R], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        """Schedule ``work`` on a worker thread; deliver result on main thread."""

        def _run() -> None:
            try:
                result = work()
            except Exception as exc:
                self._done.put(lambda err=exc: on_error(err))
                return
            self._done.put(lambda res=result: on_done(res))

        self._pool.submit(_run)

    def pump(self) -> int:
        """Drain all completed callbacks on the main thread. Returns count run."""
        executed = 0
        while True:
            try:
                callback = self._done.get_nowait()
            except queue.Empty:
                return executed
            callback()
            executed += 1

    def shutdown(self, *, wait: bool = False) -> None:
        """Shut down the thread pool cleanly."""
        if self._shutdown:
            return
        self._shutdown = True
        self._pool.shutdown(wait=wait, cancel_futures=True)

    def on_detach(self, app: object) -> None:
        _ = app
        self.shutdown(wait=False)
