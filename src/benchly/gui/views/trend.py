"""Time chart (strip chart recorder)."""

from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QVBoxLayout

from .. import theme
from .base import MonitorView

WINDOWS = [("10 s", 10), ("1 min", 60), ("10 min", 600), ("1 h", 3600), ("All", 0)]


class TrendView(MonitorView):
    def __init__(self, parent=None, show_controls: bool = True, default_window: int = 1) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.window_combo = QComboBox()
        for label, seconds in WINDOWS:
            self.window_combo.addItem(label, seconds)
        self.window_combo.setCurrentIndex(default_window)
        self.window_combo.setToolTip("Visible time window")
        self.mean_check = QCheckBox("Mean")
        self.mean_check.setChecked(True)
        self.follow_check = QCheckBox("Follow")
        self.follow_check.setChecked(True)
        self.follow_check.setToolTip("Keep auto-scaling and scrolling (uncheck to zoom/pan freely)")
        if show_controls:
            bar = QHBoxLayout()
            bar.setContentsMargins(4, 0, 4, 0)
            bar.addWidget(QLabel("Window"))
            bar.addWidget(self.window_combo)
            bar.addWidget(self.mean_check)
            bar.addWidget(self.follow_check)
            bar.addStretch()
            layout.addLayout(bar)

        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()})
        self.plot.setBackground(theme.DISPLAY_BG)
        self.plot.showGrid(x=True, y=True, alpha=0.18)
        self.plot.setClipToView(True)
        self.plot.setDownsampling(auto=True, mode="peak")
        self.plot.getPlotItem().hideButtons()
        self.curve = self.plot.plot(pen=pg.mkPen(theme.ACCENT, width=1.6))
        self.mean_line = pg.InfiniteLine(angle=0, pen=pg.mkPen(theme.WARN, width=1, style=Qt.DashLine))
        self.low_line = pg.InfiniteLine(angle=0, pen=pg.mkPen(theme.BAD, width=1, style=Qt.DotLine))
        self.high_line = pg.InfiniteLine(angle=0, pen=pg.mkPen(theme.BAD, width=1, style=Qt.DotLine))
        for line in (self.mean_line, self.low_line, self.high_line):
            line.setVisible(False)
            self.plot.addItem(line, ignoreBounds=True)
        self.plot.getViewBox().sigRangeChangedManually.connect(lambda *_: self.follow_check.setChecked(False))
        self.follow_check.toggled.connect(lambda on: on and self.plot.enableAutoRange())
        layout.addWidget(self.plot, 1)

    def set_config(self, cfg: dict) -> None:
        super().set_config(cfg)
        self.plot.setLabel("left", units=cfg.get("unit") or None)
        for line, key in ((self.low_line, "alarm_low"), (self.high_line, "alarm_high")):
            value = cfg.get(key)
            line.setVisible(value is not None)
            if value is not None:
                line.setPos(value)

    def set_data(self, t: np.ndarray, v: np.ndarray, stats: dict) -> None:
        window = self.window_combo.currentData()
        if window and len(t):
            start = np.searchsorted(t, t[-1] - window)
            t, v = t[start:], v[start:]
        self.curve.setData(t, v, connect="finite")
        mean = (stats or {}).get("mean", math.nan)
        show_mean = self.mean_check.isChecked() and mean is not None and math.isfinite(mean)
        self.mean_line.setVisible(show_mean)
        if show_mean:
            self.mean_line.setPos(mean)
        if self.follow_check.isChecked():
            self.plot.enableAutoRange()
