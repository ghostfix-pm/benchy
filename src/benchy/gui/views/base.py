"""Base class and helpers for monitor displays.

To add a display type: subclass ``MonitorView``, implement ``set_data`` and
register it in ``views/__init__.py``.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


class MonitorView(QWidget):
    # Display settings the user changed in the view, as monitor config keys
    # (e.g. {"y_per_div": 0.5}); they are saved with the monitor.
    settings_changed = Signal(dict)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cfg: dict = {}

    def set_config(self, cfg: dict) -> None:
        self.cfg = cfg
        self.update()

    def set_data(self, t: np.ndarray, v: np.ndarray, stats: dict) -> None:
        """Called at screen refresh rate with the local data window."""
        raise NotImplementedError

    # ---- helpers ---------------------------------------------------------
    @property
    def unit(self) -> str:
        return self.cfg.get("unit", "")

    @property
    def digits(self) -> int:
        return int(self.cfg.get("digits", 5))

    def alarm_state(self, value: float) -> str | None:
        if value is None or not math.isfinite(value):
            return None
        low, high = self.cfg.get("alarm_low"), self.cfg.get("alarm_high")
        if high is not None and value > high:
            return "high"
        if low is not None and value < low:
            return "low"
        return None


def nice_step(raw: float) -> float:
    if raw <= 0 or not math.isfinite(raw):
        return 1.0
    exp = math.floor(math.log10(raw))
    frac = raw / 10**exp
    nice = 1 if frac <= 1 else 2 if frac <= 2 else 5 if frac <= 5 else 10
    return nice * 10**exp


class AutoRange:
    """Scale range for meters: fixed by config, otherwise grows with the data."""

    def __init__(self) -> None:
        self.lo: float | None = None
        self.hi: float | None = None
        self._count = 0

    def update(self, cfg: dict, stats: dict) -> tuple[float, float]:
        count = int(stats.get("count", 0) or 0)
        if count < self._count:
            self.lo = self.hi = None
        self._count = count
        mn, mx = stats.get("min", math.nan), stats.get("max", math.nan)
        if mn is not None and mx is not None and math.isfinite(mn) and math.isfinite(mx):
            span = mx - mn
            if span < max(abs(mx), abs(mn)) * 0.01:
                span = max(abs(mx) * 0.02, 1e-12)
            step = nice_step(span * 1.2 / 5)
            lo, hi = math.floor((mn - span * 0.1) / step) * step, math.ceil((mx + span * 0.1) / step) * step
            if mn >= 0 > lo:
                lo = 0.0
            self.lo = lo if self.lo is None else min(self.lo, lo)
            self.hi = hi if self.hi is None else max(self.hi, hi)
        lo = cfg.get("range_min")
        hi = cfg.get("range_max")
        lo = lo if lo is not None else (self.lo if self.lo is not None else 0.0)
        hi = hi if hi is not None else (self.hi if self.hi is not None else 1.0)
        if hi <= lo:
            hi = lo + 1.0
        return lo, hi
