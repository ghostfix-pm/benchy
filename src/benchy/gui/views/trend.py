"""Time chart (strip chart recorder) with oscilloscope style vertical controls."""

from __future__ import annotations

import math
import re
import time

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from benchy.core.units import NO_PREFIX_UNITS, split_eng

from .. import theme
from .base import MonitorView, nice_step

WINDOWS = [("10 s", 10), ("1 min", 60), ("10 min", 600), ("1 h", 3600), ("All", 0)]
DIVISIONS = 8  # vertical divisions on screen, as on most oscilloscopes

_PREFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3,
           "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
_NUMBER = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([fpnuµmkKMGT]?)")


def step_125(value: float, steps: int) -> float:
    """Move ``steps`` places along the 1-2-5 sequence (…, 0.5, 1, 2, 5, 10, …)."""
    value = nice_step(abs(value) * 0.999)  # snap up onto the sequence
    for _ in range(abs(steps)):
        exp = math.floor(math.log10(value) + 1e-9)
        lead = round(value / 10**exp)
        if steps > 0:
            value = {1: 2, 2: 5, 5: 10}[lead] * 10**exp
        else:
            value = {1: 0.5, 2: 1, 5: 2}[lead] * 10**exp
    return float(f"{value:.6g}")


def format_quantity(value: float, unit: str, suffix: str = "", digits: int = 4) -> str:
    """``0.5, "V", "/div"`` -> ``"500 mV/div"``; short, without trailing zeros."""
    number, unit_text = split_eng(value, unit, digits=digits)
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return f"{number} {unit_text}{suffix}".strip()


def parse_quantity(text: str) -> float | None:
    """``"500m"``, ``"500 mV/div"``, ``"0.5"`` or ``"1e-3"`` -> number (None if unreadable)."""
    m = _NUMBER.match(text)
    if not m:
        return None
    return float(m.group(1)) * _PREFIX.get(m.group(2), 1.0)


class QuantitySpinBox(QDoubleSpinBox):
    """Spin box that reads and writes engineering notation (``500 mV``)."""

    def __init__(self, suffix: str = "", sequence_125: bool = False, digits: int = 4, parent=None) -> None:
        super().__init__(parent)
        self._unit, self._suffix, self._125, self._digits = "", suffix, sequence_125, digits
        self.setDecimals(15)
        self.setKeyboardTracking(False)
        self.setAccelerated(True)
        if sequence_125:
            self.setRange(1e-12, 1e12)
        else:
            self.setRange(-1e15, 1e15)

    def set_unit(self, unit: str) -> None:
        self._unit = unit
        self.lineEdit().setText(self.textFromValue(self.value()))

    def textFromValue(self, value: float) -> str:  # noqa: N802 - Qt API
        if self._unit in NO_PREFIX_UNITS:
            return f"{value:.{self._digits + 2}g} {self._unit}{self._suffix}".strip()
        return format_quantity(value, self._unit, self._suffix, self._digits)

    def valueFromText(self, text: str) -> float:  # noqa: N802 - Qt API
        value = parse_quantity(text)
        return self.value() if value is None else value

    def validate(self, text: str, pos: int):
        if parse_quantity(text) is not None:
            return QValidator.Acceptable, text, pos
        return QValidator.Intermediate, text, pos

    def stepBy(self, steps: int) -> None:  # noqa: N802 - Qt API
        if self._125:
            self.setValue(step_125(self.value(), steps))
        else:
            super().stepBy(steps)


class DivisionAxis(pg.AxisItem):
    """Axis whose ticks, and so the grid, mark the screen divisions in manual mode."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.divisions: tuple[float, float] | None = None  # (per division, centre)

    def tickValues(self, minVal, maxVal, size):  # noqa: N802,N803 - pyqtgraph API
        if self.divisions is None:
            return super().tickValues(minVal, maxVal, size)
        per_div, center = self.divisions
        half = DIVISIONS // 2
        major = [center + k * per_div for k in range(-half, half + 1)]
        minor = [center + k * per_div / 5 for k in range(-half * 5, half * 5 + 1) if k % 5]
        return [(per_div, major), (per_div / 5, minor)]


class TrendView(MonitorView):
    """Strip chart. Vertical: automatic, or fixed per division with a centre value."""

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
        self.follow_check.setToolTip("Scroll with new samples (and auto-scale when the vertical\n"
                                     "scale is automatic). Uncheck to zoom and pan freely.")

        self.auto_check = QCheckBox("Auto")
        self.auto_check.setChecked(True)
        self.auto_check.setToolTip("Automatic vertical scale. Uncheck to set the scale per division\n"
                                   "and the offset yourself, like on an oscilloscope.")
        self.div_spin = QuantitySpinBox("/div", sequence_125=True)
        self.div_spin.setValue(1.0)
        self.div_spin.setToolTip(f"Vertical scale per division ({DIVISIONS} divisions).\n"
                                 "Arrows or mouse wheel step 1-2-5; you can also type, e.g. 20m.")
        self.center_spin = QuantitySpinBox(digits=7)
        self.center_spin.setToolTip("Offset: the value at the centre of the screen.\n"
                                    "Arrows or mouse wheel move it by half a division.")
        self.autoset_button = QPushButton("Autoset")
        self.autoset_button.setToolTip("Fit the visible data: pick the scale and centre once")

        if show_controls:
            bar = QHBoxLayout()
            bar.setContentsMargins(4, 0, 4, 0)
            bar.addWidget(QLabel("Window"))
            bar.addWidget(self.window_combo)
            bar.addWidget(self.mean_check)
            bar.addWidget(self.follow_check)
            bar.addStretch()
            layout.addLayout(bar)
            vbar = QHBoxLayout()
            vbar.setContentsMargins(4, 0, 4, 0)
            vbar.addWidget(QLabel("Vertical"))
            vbar.addWidget(self.auto_check)
            vbar.addWidget(self.div_spin, 1)
            vbar.addWidget(QLabel("Offset"))
            vbar.addWidget(self.center_spin, 1)
            vbar.addWidget(self.autoset_button)
            layout.addLayout(vbar)

        self.axis = DivisionAxis("left")
        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem(), "left": self.axis})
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
        layout.addWidget(self.plot, 1)

        # Settings changed here but not yet seen back in the config, and when.
        self._local: tuple[float | None, float] | None = None
        self._local_time = 0.0
        self._last_t: np.ndarray = np.empty(0)
        self._last_v: np.ndarray = np.empty(0)

        self.plot.getViewBox().sigYRangeChanged.connect(self._show_auto_scale)
        self.plot.getViewBox().sigRangeChangedManually.connect(lambda *_: self.follow_check.setChecked(False))
        self.follow_check.toggled.connect(lambda on: on and self._apply_ranges())
        self.auto_check.toggled.connect(self._auto_toggled)
        self.div_spin.valueChanged.connect(self._knob_turned)
        self.center_spin.valueChanged.connect(self._knob_turned)
        self.autoset_button.clicked.connect(self.autoset)
        self._show_vertical(None, 0.0)

    # ---- vertical settings ------------------------------------------------
    @property
    def per_div(self) -> float | None:
        """Units per division, or None when the vertical scale is automatic."""
        return None if self.auto_check.isChecked() else self.div_spin.value()

    @property
    def center(self) -> float:
        return self.center_spin.value()

    def set_vertical(self, per_div: float | None, center: float = 0.0) -> None:
        """Set the vertical scale as the user would, and save it."""
        self._show_vertical(per_div, center)
        self._changed_here()

    def autoset(self) -> None:
        """Choose a 1-2-5 scale and a centre that fit the visible data."""
        v = self._last_v[np.isfinite(self._last_v)] if len(self._last_v) else self._last_v
        if not len(v):
            return
        lo, hi = float(v.min()), float(v.max())
        span = hi - lo
        if span <= max(abs(lo), abs(hi)) * 1e-9:
            span = max(abs(hi) * 0.02, 1e-9)
        per_div = nice_step(span / (DIVISIONS * 0.8))  # data fills about 80 % of the screen
        center = round((lo + hi) / 2 / (per_div / 10)) * (per_div / 10)
        self.set_vertical(per_div, center)

    def _auto_toggled(self, auto: bool) -> None:
        if auto:
            self.set_vertical(None, self.center)
            return
        # Like a scope leaving auto: keep what is on screen, rounded to 1-2-5.
        lo, hi = self.plot.getViewBox().viewRange()[1]
        per_div = nice_step((hi - lo) / DIVISIONS)
        center = round((lo + hi) / 2 / (per_div / 10)) * (per_div / 10)
        self.set_vertical(per_div, center)

    def _show_auto_scale(self, *_) -> None:
        """In auto mode the greyed-out knobs show what is on screen."""
        if not self.auto_check.isChecked():
            return
        lo, hi = self.plot.getViewBox().viewRange()[1]
        for spin, value in ((self.div_spin, (hi - lo) / DIVISIONS), (self.center_spin, (lo + hi) / 2)):
            spin.blockSignals(True)
            spin.setValue(float(f"{value:.3g}") if spin is self.div_spin else value)
            spin.blockSignals(False)

    def _knob_turned(self) -> None:
        self.center_spin.setSingleStep(self.div_spin.value() / 2)
        self._apply_ranges()
        self._changed_here()

    def _show_vertical(self, per_div: float | None, center: float) -> None:
        """Update the controls and the plot without saving."""
        for w in (self.auto_check, self.div_spin, self.center_spin):
            w.blockSignals(True)
        self.auto_check.setChecked(per_div is None)
        if per_div is not None:
            self.div_spin.setValue(per_div)
        self.center_spin.setValue(center)
        self.center_spin.setSingleStep(self.div_spin.value() / 2)
        for w in (self.auto_check, self.div_spin, self.center_spin):
            w.blockSignals(False)
        manual = per_div is not None
        self.div_spin.setEnabled(manual)
        self.center_spin.setEnabled(manual)
        self.plot.getViewBox().setMouseEnabled(x=True, y=not manual)
        self._apply_ranges()
        self._show_auto_scale()

    def _changed_here(self) -> None:
        self._local = (self.per_div, self.center)
        self._local_time = time.monotonic()
        self.settings_changed.emit({"y_per_div": self.per_div, "y_center": self.center})

    def _apply_ranges(self) -> None:
        vb = self.plot.getViewBox()
        per_div = self.per_div
        if per_div is None:
            self.axis.divisions = None
            if self.follow_check.isChecked():
                vb.enableAutoRange()
        else:
            self.axis.divisions = (per_div, self.center)
            half = per_div * DIVISIONS / 2
            vb.disableAutoRange(axis=pg.ViewBox.YAxis)
            vb.setYRange(self.center - half, self.center + half, padding=0)
            if self.follow_check.isChecked():
                vb.enableAutoRange(axis=pg.ViewBox.XAxis)
        self.axis.picture = None  # redraw ticks and grid
        self.axis.update()

    # ---- MonitorView --------------------------------------------------------
    def set_config(self, cfg: dict) -> None:
        super().set_config(cfg)
        unit = cfg.get("unit") or ""
        self.plot.setLabel("left", units=unit or None)
        self.div_spin.set_unit(unit)
        self.center_spin.set_unit(unit)
        for line, key in ((self.low_line, "alarm_low"), (self.high_line, "alarm_high")):
            value = cfg.get(key)
            line.setVisible(value is not None)
            if value is not None:
                line.setPos(value)
        saved = (cfg.get("y_per_div"), float(cfg.get("y_center") or 0.0))
        if self._local is not None:
            # A change made here is on its way to the backend: don't let an
            # older config turn the knobs back. Give up after a few seconds.
            if _same(saved, self._local) or time.monotonic() - self._local_time > 5:
                self._local = None
            else:
                return
        if not _same(saved, (self.per_div, self.center)):
            self._show_vertical(*saved)

    def set_data(self, t: np.ndarray, v: np.ndarray, stats: dict) -> None:
        window = self.window_combo.currentData()
        if window and len(t):
            start = np.searchsorted(t, t[-1] - window)
            t, v = t[start:], v[start:]
        self._last_t, self._last_v = t, v
        self.curve.setData(t, v, connect="finite")
        mean = (stats or {}).get("mean", math.nan)
        show_mean = self.mean_check.isChecked() and mean is not None and math.isfinite(mean)
        self.mean_line.setVisible(show_mean)
        if show_mean:
            self.mean_line.setPos(mean)
        if self.follow_check.isChecked():
            self._apply_ranges()


def _same(a: tuple[float | None, float], b: tuple[float | None, float]) -> bool:
    (div_a, c_a), (div_b, c_b) = a, b
    if div_a is None or div_b is None:
        return div_a is None and div_b is None  # in auto mode the centre is not used
    if not math.isclose(div_a, div_b, rel_tol=1e-9):
        return False
    return math.isclose(c_a, c_b, rel_tol=1e-9, abs_tol=1e-15)
