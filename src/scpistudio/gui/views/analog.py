"""Analog needle gauge with alarm zones and a smoothly moving needle."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF

from scpistudio.core.units import format_eng, split_eng

from .. import theme
from .base import AutoRange, MonitorView

START_DEG = 225.0
SPAN_DEG = 270.0


class AnalogView(MonitorView):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._target = math.nan
        self._shown = math.nan
        self._range = AutoRange()
        self._lo, self._hi = 0.0, 1.0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._animate)
        self.setMinimumSize(160, 140)

    def set_data(self, t: np.ndarray, v: np.ndarray, stats: dict) -> None:
        self._target = float(v[-1]) if len(v) else math.nan
        self._lo, self._hi = self._range.update(self.cfg, stats or {})
        if not math.isfinite(self._shown):
            self._shown = self._target
        if not self._timer.isActive():
            self._timer.start()

    def _animate(self) -> None:
        if not (math.isfinite(self._target) and math.isfinite(self._shown)):
            self._shown = self._target
            self._timer.stop()
        else:
            diff = self._target - self._shown
            if abs(diff) <= (self._hi - self._lo) * 1e-4:
                self._shown = self._target
                self._timer.stop()
            else:
                self._shown += diff * 0.25
        self.update()

    def _angle(self, value: float) -> float:
        frac = (value - self._lo) / (self._hi - self._lo)
        return START_DEG - min(1.02, max(-0.02, frac)) * SPAN_DEG

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.DISPLAY_BG))
        p.drawRoundedRect(QRectF(4, 4, w - 8, h - 8), 10, 10)

        radius = max(20.0, min(w / 2 - 20, (h - 24) / 2.0))
        c = QPointF(w / 2, 14 + radius)
        arc_w = radius * 0.08

        def arc(r: float, a0: float, a1: float, color: str, width: float) -> None:
            p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.FlatCap))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), int(a0 * 16), int((a1 - a0) * 16))

        def point(angle: float, r: float) -> QPointF:
            rad = math.radians(angle)
            return QPointF(c.x() + math.cos(rad) * r, c.y() - math.sin(rad) * r)

        ring = radius * 0.92
        arc(ring, START_DEG, START_DEG - SPAN_DEG, theme.PANEL2, arc_w)
        lo_alarm, hi_alarm = self.cfg.get("alarm_low"), self.cfg.get("alarm_high")
        if hi_alarm is not None and hi_alarm < self._hi:
            arc(ring, self._angle(max(hi_alarm, self._lo)), START_DEG - SPAN_DEG, theme.BAD, arc_w)
        if lo_alarm is not None and lo_alarm > self._lo:
            arc(ring, START_DEG, self._angle(min(lo_alarm, self._hi)), theme.BAD, arc_w)

        alarm = self.alarm_state(self._target)
        color = theme.BAD if alarm else theme.ACCENT
        if math.isfinite(self._shown):
            arc(radius * 0.80, START_DEG, self._angle(self._shown), color, arc_w * 0.5)

        # scale
        label_font = QFont(self.font())
        label_font.setPixelSize(max(8, int(radius * 0.09)))
        p.setFont(label_font)
        for i in range(51):
            angle = START_DEG - SPAN_DEG * i / 50
            major = i % 5 == 0
            p.setPen(QPen(QColor(theme.TEXT if major else theme.MUTED), 2 if major else 1))
            p.drawLine(point(angle, radius * (0.70 if major else 0.73)), point(angle, radius * 0.77))
            if i % 10 == 0:
                value = self._lo + (self._hi - self._lo) * i / 50
                number, prefix = split_eng(value, "", 3)
                lp = point(angle, radius * 0.56)
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(lp.x() - 30, lp.y() - 10, 60, 20), Qt.AlignCenter, f"{number}{prefix}")

        # needle
        if math.isfinite(self._shown):
            angle = self._angle(self._shown)
            tip = point(angle, radius * 0.74)
            left = point(angle + 90, radius * 0.035)
            right = point(angle - 90, radius * 0.035)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.WARN))
            p.drawPolygon(QPolygonF([left, tip, right]))
        p.setBrush(QColor(theme.PANEL2))
        p.setPen(QPen(QColor(theme.WARN), 2))
        p.drawEllipse(c, radius * 0.06, radius * 0.06)

        # readout
        value_font = theme.mono_font(10, bold=True)
        value_font.setPixelSize(max(10, int(radius * 0.2)))
        p.setFont(value_font)
        p.setPen(QColor(theme.BAD if alarm else theme.LCD))
        p.drawText(QRectF(0, c.y() + radius * 0.44, w, radius * 0.3), Qt.AlignCenter,
                   format_eng(self._target, self.unit, self.digits))
        name_font = QFont(self.font())
        name_font.setPixelSize(max(9, int(radius * 0.1)))
        p.setFont(name_font)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, c.y() + radius * 0.76, w, radius * 0.2), Qt.AlignCenter,
                   self.cfg.get("name") or self.cfg.get("query", ""))
        p.end()
