"""Digital readout on top of a trend chart."""

from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import QVBoxLayout

from .base import MonitorView
from .digital import DigitalView
from .trend import TrendView


class ComboView(MonitorView):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.digital = DigitalView(compact=True)
        self.trend = TrendView()
        self.trend.settings_changed.connect(self.settings_changed)
        layout.addWidget(self.digital, 2)
        layout.addWidget(self.trend, 3)

    def set_config(self, cfg: dict) -> None:
        super().set_config(cfg)
        self.digital.set_config(cfg)
        self.trend.set_config(cfg)

    def set_data(self, t: np.ndarray, v: np.ndarray, stats: dict) -> None:
        self.digital.set_data(t, v, stats)
        self.trend.set_data(t, v, stats)
