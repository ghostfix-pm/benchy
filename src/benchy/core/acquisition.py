"""Periodic sampling of monitors.

One worker thread per instrument serialises all queries on that link and
schedules every running monitor at its own rate. When the link cannot keep up,
monitors are served round-robin as fast as the link allows.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from itertools import islice
from typing import Callable

from .instrument import Instrument
from .models import MonitorConfig
from .parsing import parse_value
from .statistics import RunningStats
from .transports import NotConnectedError, TransportClosed, TransportError

log = logging.getLogger(__name__)


class SampleBuffer:
    """Ring buffer with absolute indexes so clients can fetch only new samples."""

    def __init__(self, maxlen: int) -> None:
        self._lock = threading.Lock()
        self._t: deque[float] = deque(maxlen=maxlen)
        self._v: deque[float] = deque(maxlen=maxlen)
        self._total = 0
        self.generation = 0  # incremented on clear()

    def resize(self, maxlen: int) -> None:
        with self._lock:
            if maxlen != self._t.maxlen:
                self._t = deque(self._t, maxlen=maxlen)
                self._v = deque(self._v, maxlen=maxlen)

    def append(self, t: float, v: float) -> None:
        with self._lock:
            self._t.append(t)
            self._v.append(v)
            self._total += 1

    def clear(self) -> None:
        with self._lock:
            self._t.clear()
            self._v.clear()
            self._total = 0
            self.generation += 1

    def read(self, generation: int, index: int) -> tuple[int, int, list[float], list[float]]:
        """Samples after ``index``; everything if ``generation`` is stale."""
        with self._lock:
            n = len(self._t)
            first = self._total - n
            start = index if generation == self.generation else first
            start = min(max(start, first), self._total)
            k = self._total - start
            if k == 0:
                return self.generation, self._total, [], []
            return (self.generation, self._total,
                    list(islice(self._t, n - k, n)), list(islice(self._v, n - k, n)))


class MonitorRuntime:
    def __init__(self, config: MonitorConfig) -> None:
        self.config = config
        self.buffer = SampleBuffer(config.history)
        self.stats = RunningStats()
        self.running = False
        self.errors = 0
        self.last_error = ""
        self.next_due = 0.0
        self._recent: deque[float] = deque(maxlen=50)

    @property
    def period(self) -> float:
        return 1.0 / max(self.config.rate_hz, 1e-4)

    def record(self, t: float, value: float) -> None:
        self.buffer.append(t, value)
        self.stats.add(value, t)
        self._recent.append(t)

    def actual_rate(self) -> float:
        if not self.running or len(self._recent) < 2:
            return 0.0
        span = self._recent[-1] - self._recent[0]
        return (len(self._recent) - 1) / span if span > 0 else 0.0

    def reset(self) -> None:
        self.buffer.clear()
        self.stats.reset()
        self._recent.clear()
        self.errors, self.last_error = 0, ""

    def status(self) -> dict:
        return {
            "running": self.running,
            "errors": self.errors,
            "last_error": self.last_error,
            "rate": self.actual_rate(),
        }


class InstrumentWorker(threading.Thread):
    def __init__(self, instrument: Instrument, monitors: Callable[[], list[MonitorRuntime]]) -> None:
        super().__init__(daemon=True, name=f"acq-{instrument.config.name}")
        self.instrument = instrument
        self._monitors = monitors
        self._stop_event = threading.Event()
        self._wake = threading.Event()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            active = [m for m in self._monitors() if m.running]
            if not active:
                self._wait(0.5)
                continue
            mon = min(active, key=lambda m: m.next_due)
            delay = mon.next_due - time.monotonic()
            if delay > 0:
                self._wait(min(delay, 0.5))
                continue
            self._sample(mon)
            now = time.monotonic()
            mon.next_due += mon.period
            if mon.next_due < now:  # link slower than requested: don't burst to catch up
                mon.next_due = now

    def _wait(self, seconds: float) -> None:
        self._wake.wait(seconds)
        self._wake.clear()

    def _sample(self, mon: MonitorRuntime) -> None:
        cfg = mon.config
        stamp = time.time()
        try:
            response = self.instrument.query(cfg.query)
            value = parse_value(response, cfg.field_index) * cfg.scale + cfg.offset
        except (NotConnectedError, TransportClosed) as exc:
            for m in self._monitors():
                m.running = False
                m.last_error = f"Stopped: {exc}"
            return
        except (TransportError, ValueError) as exc:
            mon.errors += 1
            mon.last_error = str(exc)
            log.debug("%s: %s", cfg.title, exc)
            return
        mon.record(stamp, value)
