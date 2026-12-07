"""Run blocking backend calls on a worker thread and get the result in the GUI thread."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot

_pending: set["_Task"] = set()


class _Task(QObject):
    done = Signal(object)
    failed = Signal(object)

    def __init__(self, on_done, on_error) -> None:
        super().__init__()
        self._on_done, self._on_error = on_done, on_error
        # The task object lives in the GUI thread: queued slots run there.
        self.done.connect(self._handle_done, Qt.QueuedConnection)
        self.failed.connect(self._handle_failed, Qt.QueuedConnection)

    @Slot(object)
    def _handle_done(self, result: Any) -> None:
        _pending.discard(self)
        if self._on_done:
            self._on_done(result)

    @Slot(object)
    def _handle_failed(self, exc: Exception) -> None:
        _pending.discard(self)
        if self._on_error:
            self._on_error(exc)


class _Runner(QRunnable):
    def __init__(self, fn: Callable[[], Any], task: _Task) -> None:
        super().__init__()
        self.fn, self.task = fn, task

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001
            self.task.failed.emit(exc)
        else:
            self.task.done.emit(result)


def run_async(fn: Callable[[], Any], on_done: Callable[[Any], None] | None = None,
              on_error: Callable[[Exception], None] | None = None) -> None:
    task = _Task(on_done, on_error)
    _pending.add(task)
    QThreadPool.globalInstance().start(_Runner(fn, task))
