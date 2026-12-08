"""SQLite 持久化操作队列的单 Worker。"""

from __future__ import annotations

import threading
from collections.abc import Callable

from club_news.web.services import ConsoleService


class OperationWorker:
    def __init__(self, service: ConsoleService, *, interval_seconds: float = 0.4) -> None:
        self._service = service
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._activity = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._service.recover_running_operations()
        self._thread = threading.Thread(
            target=self._run, name="club-news-operation-worker", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def notify(self) -> None:
        self._wake.set()

    def pause_if_idle(self) -> bool:
        if not self._activity.acquire(blocking=False):
            return False
        try:
            self._stop.set()
            self._wake.set()
            return True
        finally:
            self._activity.release()

    def _run(self) -> None:
        while True:
            with self._activity:
                if self._stop.is_set():
                    return
                operation_id = self._service.next_queued_operation()
                if operation_id is not None:
                    self._service.execute_operation(operation_id)
                    continue
            self._wake.wait(self._interval)
            self._wake.clear()


WorkerFactory = Callable[[ConsoleService], OperationWorker]
