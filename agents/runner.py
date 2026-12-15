"""PriorityRunner: runs agent jobs in parallel, critical jobs first.

    submit(fn, critical=True/False) -> Future

A fixed number of worker threads take jobs from one queue. Critical jobs jump ahead of
every normal job that is still WAITING (a job already running is never interrupted).
Jobs of the same priority run in the order they were submitted.
"""
import itertools
import queue
import threading
from concurrent.futures import Future
from typing import Callable

_CRITICAL, _NORMAL, _STOP = 0, 1, 2


class PriorityRunner:
    def __init__(self, workers: int = 4):
        self._queue: queue.PriorityQueue = queue.PriorityQueue()
        self._seq = itertools.count()
        self._threads = [threading.Thread(target=self._work, daemon=True, name=f"agent-worker-{i}")
                         for i in range(workers)]
        for t in self._threads:
            t.start()

    def submit(self, fn: Callable, critical: bool = False) -> Future:
        future: Future = Future()
        self._queue.put((_CRITICAL if critical else _NORMAL, next(self._seq), fn, future))
        return future

    def _work(self) -> None:
        while True:
            priority, _, fn, future = self._queue.get()
            if priority == _STOP:
                return
            if not future.set_running_or_notify_cancel():
                continue
            try:
                future.set_result(fn())
            except BaseException as e:   # never let one bad job kill a worker
                future.set_exception(e)

    def shutdown(self) -> None:
        """Finish the jobs already queued, then stop the workers."""
        for _ in self._threads:
            self._queue.put((_STOP, next(self._seq), None, None))
        for t in self._threads:
            t.join()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.shutdown()
