"""Distribution of the recent samples with a normal fit."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QVBoxLayout

from scpistudio.core.units import format_eng

from .. import theme
from .base import MonitorView


class HistogramView(MonitorView):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.info = QLabel()
        self.info.setProperty("muted", True)
        self.info.setContentsMargins(6, 0, 0, 0)
        layout.addWidget(self.info)
        self.plot = pg.PlotWidget()
        self.plot.setBackground(theme.DISPLAY_BG)
        self.plot.showGrid(x=True, y=True, alpha=0.18)
        self.plot.setLabel("left", "count")
        self.plot.getPlotItem().hideButtons()
        fill = QColor(theme.ACCENT)
        fill.setAlpha(150)
        self.bars = pg.BarGraphItem(x0=[], x1=[], height=[], brush=fill, pen=pg.mkPen(theme.ACCENT))
        self.plot.addItem(self.bars)
        self.fit = self.plot.plot(pen=pg.mkPen(theme.WARN, width=2))
        self.mean_line = pg.InfiniteLine(angle=90, pen=pg.mkPen(theme.WARN, width=1.5))
        self.sigma_lines = [pg.InfiniteLine(angle=90, pen=pg.mkPen(theme.MUTED, style=Qt.DashLine)) for _ in range(2)]
        for line in (self.mean_line, *self.sigma_lines):
            self.plot.addItem(line)
        layout.addWidget(self.plot, 1)

    def set_config(self, cfg: dict) -> None:
        super().set_config(cfg)
        self.plot.setLabel("bottom", units=cfg.get("unit") or None)

    def set_data(self, t: np.ndarray, v: np.ndarray, stats: dict) -> None:
        values = v[np.isfinite(v)]
        n = values.size
        if n < 2:
            self.bars.setOpts(x0=[], x1=[], height=[])
            self.fit.setData([], [])
            self.info.setText("Waiting for data…")
            return
        bins = int(np.clip(np.sqrt(n), 5, 60))
        counts, edges = np.histogram(values, bins=bins)
        self.bars.setOpts(x0=edges[:-1], x1=edges[1:], height=counts)
        mean, std = float(values.mean()), float(values.std(ddof=1))
        self.mean_line.setPos(mean)
        if std > 0:
            xs = np.linspace(edges[0], edges[-1], 200)
            pdf = n * (edges[1] - edges[0]) * np.exp(-0.5 * ((xs - mean) / std) ** 2) / (std * np.sqrt(2 * np.pi))
            self.fit.setData(xs, pdf)
            for line, k in zip(self.sigma_lines, (-1, 1)):
                line.setPos(mean + k * std)
        u, d = self.unit, self.digits
        self.info.setText(f"Last {n} samples   μ = {format_eng(mean, u, d)}   σ = {format_eng(std, u, 3)}")
