"""Bench multimeter style readout with a bargraph."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen

from scpistudio.core.units import format_eng, split_eng

from .. import theme
from .base import AutoRange, MonitorView


class DigitalView(MonitorView):
    def __init__(self, parent=None, compact: bool = False) -> None:
        super().__init__(parent)
        self.compact = compact
        self._value = math.nan
        self._stats: dict = {}
        self._range = AutoRange()
        self._lo, self._hi = 0.0, 1.0
        self.setMinimumSize(180, 70 if compact else 120)

    def set_data(self, t: np.ndarray, v: np.ndarray, stats: dict) -> None:
        self._value = float(v[-1]) if len(v) else math.nan
        self._stats = stats or {}
        self._lo, self._hi = self._range.update(self.cfg, self._stats)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        outer = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.DISPLAY_BG))
        p.drawRoundedRect(outer, 10, 10)
        r = outer.adjusted(14, 8, -14, -8)

        alarm = self.alarm_state(self._value)
        color = QColor(theme.BAD if alarm else theme.LCD)
        small_h = max(11.0, min(18.0, r.height() * 0.11))

        # header: name + alarm flag
        f = QFont(self.font())
        f.setPixelSize(int(small_h))
        p.setFont(f)
        header = QRectF(r.left(), r.top(), r.width(), small_h * 1.4)
        p.setPen(QColor(theme.MUTED))
        p.drawText(header, Qt.AlignLeft | Qt.AlignVCenter, self.cfg.get("name") or self.cfg.get("query", ""))
        if alarm:
            p.setPen(QColor(theme.BAD))
            p.drawText(header, Qt.AlignRight | Qt.AlignVCenter, "▲ HIGH ALARM" if alarm == "high" else "▼ LOW ALARM")

        footer_h = 0.0 if self.compact else small_h * 1.5
        bar_h = 0.0 if self.compact else max(8.0, r.height() * 0.09)
        num_rect = QRectF(r.left(), header.bottom(), r.width(),
                          r.height() - header.height() - footer_h - bar_h - (small_h if bar_h else 0))
        self._draw_number(p, num_rect, color)

        if bar_h:
            bar = QRectF(r.left(), num_rect.bottom(), r.width(), bar_h)
            self._draw_bar(p, bar, color, small_h)
            foot = QRectF(r.left(), r.bottom() - footer_h, r.width(), footer_h)
            self._draw_footer(p, foot, small_h)
        p.end()

    def _draw_number(self, p: QPainter, rect: QRectF, color: QColor) -> None:
        number, unit = split_eng(self._value, self.unit, self.digits)
        if not number.startswith("-"):
            number = " " + number  # keep width stable when the sign changes
        num_font = theme.mono_font(10, bold=True)
        unit_font = QFont(self.font())
        unit_font.setBold(True)
        size = rect.height() * 0.78
        for _ in range(3):  # shrink until it fits
            num_font.setPixelSize(max(8, int(size)))
            unit_font.setPixelSize(max(8, int(size * 0.42)))
            width = QFontMetricsF(num_font).horizontalAdvance(number) + \
                QFontMetricsF(unit_font).horizontalAdvance(" " + unit)
            if width <= rect.width() * 0.96:
                break
            size *= rect.width() * 0.96 / width
        fm = QFontMetricsF(num_font)
        wn = fm.horizontalAdvance(number)
        wu = QFontMetricsF(unit_font).horizontalAdvance(" " + unit)
        x = rect.center().x() - (wn + wu) / 2
        baseline = rect.center().y() + (fm.ascent() - fm.descent()) / 2
        p.setPen(color)
        p.setFont(num_font)
        p.drawText(QPointF(x, baseline), number)
        p.setFont(unit_font)
        p.drawText(QPointF(x + wn, baseline), " " + unit)

    def _draw_bar(self, p: QPainter, bar: QRectF, color: QColor, small_h: float) -> None:
        lo, hi = self._lo, self._hi
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.PANEL2))
        p.drawRoundedRect(bar, 3, 3)
        if math.isfinite(self._value):
            frac = min(1.0, max(0.0, (self._value - lo) / (hi - lo)))
            zero = min(1.0, max(0.0, (0 - lo) / (hi - lo))) if lo < 0 < hi else 0.0
            a, b = sorted((zero, frac))
            p.setBrush(color)
            p.drawRoundedRect(QRectF(bar.left() + a * bar.width(), bar.top(), (b - a) * bar.width(), bar.height()), 3, 3)
        p.setPen(QPen(QColor(theme.BG), 1))
        for i in range(1, 10):
            x = bar.left() + bar.width() * i / 10
            p.drawLine(QPointF(x, bar.top()), QPointF(x, bar.top() + bar.height() * (0.5 if i != 5 else 1)))
        f = QFont(self.font())
        f.setPixelSize(int(small_h * 0.85))
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        lab = QRectF(bar.left(), bar.bottom(), bar.width(), small_h)
        p.drawText(lab, Qt.AlignLeft | Qt.AlignTop, format_eng(lo, self.unit, 3))
        p.drawText(lab, Qt.AlignRight | Qt.AlignTop, format_eng(hi, self.unit, 3))

    def _draw_footer(self, p: QPainter, rect: QRectF, small_h: float) -> None:
        s = self._stats
        f = theme.mono_font(9)
        f.setPixelSize(int(small_h * 0.9))
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        u, d = self.unit, min(self.digits, 5)
        text = (f"MIN {format_eng(s.get('min'), u, d)}    AVG {format_eng(s.get('mean'), u, d)}"
                f"    MAX {format_eng(s.get('max'), u, d)}")
        p.drawText(rect, Qt.AlignCenter, text)
