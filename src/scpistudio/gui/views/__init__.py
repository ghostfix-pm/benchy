"""Registry of display types: key -> (label, class)."""

from __future__ import annotations

from .analog import AnalogView
from .base import MonitorView
from .combo import ComboView
from .digital import DigitalView
from .histogram import HistogramView
from .trend import TrendView

VIEW_TYPES: dict[str, tuple[str, type[MonitorView]]] = {
    "digital": ("Digital meter", DigitalView),
    "analog": ("Analog gauge", AnalogView),
    "trend": ("Trend chart", TrendView),
    "combo": ("Digital + trend", ComboView),
    "histogram": ("Histogram", HistogramView),
}


def create_view(key: str) -> MonitorView:
    _, cls = VIEW_TYPES.get(key, VIEW_TYPES["digital"])
    return cls()


__all__ = ["VIEW_TYPES", "MonitorView", "create_view"]
