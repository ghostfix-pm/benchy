"""Statistics side panel of a monitor window."""

from __future__ import annotations

import math

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QPushButton

from scpistudio.core.units import format_eng

from . import theme

ROWS = [
    ("last", "Last"), ("mean", "Mean"), ("min", "Min"), ("max", "Max"), ("p2p", "Pk-Pk"),
    ("std", "Std dev"), ("rms", "RMS"), ("median", "Median*"), ("slope", "Trend*"),
    ("count", "Samples"), ("duration", "Duration"), ("rate", "Rate"), ("errors", "Errors"),
]


def _duration(seconds: float) -> str:
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class StatsPanel(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumWidth(190)
        grid = QGridLayout(self)
        grid.setContentsMargins(10, 8, 10, 8)
        grid.setVerticalSpacing(3)
        title = QLabel("Statistics")
        title.setProperty("heading", True)
        grid.addWidget(title, 0, 0, 1, 2)
        self._values: dict[str, QLabel] = {}
        font = theme.mono_font(9.5)
        for row, (key, label) in enumerate(ROWS, start=1):
            name = QLabel(label)
            name.setProperty("muted", True)
            value = QLabel("-")
            value.setFont(font)
            grid.addWidget(name, row, 0)
            grid.addWidget(value, row, 1)
            self._values[key] = value
        note = QLabel("* over the buffered window")
        note.setProperty("muted", True)
        note.setStyleSheet("font-size: 10px;")
        grid.addWidget(note, len(ROWS) + 1, 0, 1, 2)
        copy = QPushButton("Copy")
        copy.setToolTip("Copy the statistics to the clipboard")
        copy.clicked.connect(self._copy)
        grid.addWidget(copy, len(ROWS) + 2, 0, 1, 2)
        grid.setRowStretch(len(ROWS) + 3, 1)

    def update_stats(self, cfg: dict, stats: dict, window: dict, status: dict) -> None:
        u, d = cfg.get("unit", ""), int(cfg.get("digits", 5))
        s = stats or {}
        text = {k: format_eng(s.get(k), u, d) for k in ("last", "mean", "min", "max", "p2p", "rms")}
        text["std"] = format_eng(s.get("std"), u, 4)
        text["median"] = format_eng(window.get("median"), u, d)
        slope = window.get("slope", math.nan)
        text["slope"] = "-" if not math.isfinite(slope) else format_eng(slope * 60, u, 3) + "/min"
        text["count"] = f"{s.get('count', 0):,}"
        text["duration"] = _duration(s.get("duration", 0))
        rate = status.get("rate", 0.0) or 0.0
        text["rate"] = f"{rate:.2f} / {cfg.get('rate_hz', 0):g} Hz"
        errors = status.get("errors", 0)
        text["errors"] = str(errors)
        for key, value in text.items():
            self._values[key].setText(value)
        self._values["errors"].setStyleSheet(f"color: {theme.BAD};" if errors else "")
        self._values["errors"].setToolTip(status.get("last_error", ""))
        slow = status.get("running") and rate and rate < 0.8 * float(cfg.get("rate_hz", 0))
        self._values["rate"].setStyleSheet(f"color: {theme.WARN};" if slow and s.get("count", 0) > 20 else "")
        self._values["rate"].setToolTip("Actual / requested. Orange = the link cannot keep up." if slow else "")

    def _copy(self) -> None:
        lines = [f"{label.rstrip('*')}\t{self._values[key].text()}" for key, label in ROWS]
        QGuiApplication.clipboard().setText("\n".join(lines))
