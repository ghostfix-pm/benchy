"""Statistics for monitored values.

``RunningStats`` keeps exact session statistics in O(1) memory (Welford's
algorithm) and ``window_stats`` analyses the recent buffer with numpy.
"""

from __future__ import annotations

import math
from typing import Sequence

import numpy as np


class RunningStats:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.count = 0
        self._mean = 0.0
        self._m2 = 0.0
        self._sumsq = 0.0
        self.min = math.inf
        self.max = -math.inf
        self.last = math.nan
        self.first_time: float | None = None
        self.last_time: float | None = None

    def add(self, value: float, t: float | None = None) -> None:
        self.last = value
        if t is not None:
            if self.first_time is None:
                self.first_time = t
            self.last_time = t
        if not math.isfinite(value):
            return
        self.count += 1
        delta = value - self._mean
        self._mean += delta / self.count
        self._m2 += delta * (value - self._mean)
        self._sumsq += value * value
        self.min = min(self.min, value)
        self.max = max(self.max, value)

    @property
    def mean(self) -> float:
        return self._mean if self.count else math.nan

    @property
    def std(self) -> float:
        return math.sqrt(self._m2 / (self.count - 1)) if self.count > 1 else math.nan

    @property
    def rms(self) -> float:
        return math.sqrt(self._sumsq / self.count) if self.count else math.nan

    @property
    def p2p(self) -> float:
        return self.max - self.min if self.count else math.nan

    def to_dict(self) -> dict:
        empty = self.count == 0
        return {
            "count": self.count,
            "last": self.last,
            "mean": self.mean,
            "std": self.std,
            "min": math.nan if empty else self.min,
            "max": math.nan if empty else self.max,
            "p2p": self.p2p,
            "rms": self.rms,
            "duration": (self.last_time - self.first_time)
            if self.first_time is not None and self.last_time is not None
            else 0.0,
        }


def window_stats(t: Sequence[float], v: Sequence[float]) -> dict:
    """Median and linear trend (slope per second) of a data window."""
    values = np.asarray(v, dtype=float)
    times = np.asarray(t, dtype=float)
    mask = np.isfinite(values)
    values, times = values[mask], times[mask]
    out = {"median": math.nan, "slope": math.nan, "n": int(values.size)}
    if values.size:
        out["median"] = float(np.median(values))
    if values.size >= 3 and np.ptp(times) > 0:
        out["slope"] = float(np.polyfit(times - times[0], values, 1)[0])
    return out
