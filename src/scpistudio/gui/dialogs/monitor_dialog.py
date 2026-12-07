"""Add / edit a monitor: what to query, how fast, and how to display it."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from scpistudio.core.instrument import MAX_RATE_HZ
from scpistudio.core.parsing import parse_value
from scpistudio.core.presets import COMMON_UNITS, presets_for
from scpistudio.core.units import format_eng

from .. import theme
from ..async_call import run_async
from ..views import VIEW_TYPES


def _float_spin(decimals: int = 6) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setDecimals(decimals)
    s.setRange(-1e12, 1e12)
    return s


class _OptionalValue(QWidget):
    """Checkbox + number, e.g. an optional alarm limit."""

    def __init__(self, label: str, value: float | None) -> None:
        super().__init__()
        self.check = QCheckBox(label)
        self.spin = _float_spin()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.check)
        lay.addWidget(self.spin, 1)
        self.check.toggled.connect(self.spin.setEnabled)
        self.check.setChecked(value is not None)
        self.spin.setEnabled(value is not None)
        if value is not None:
            self.spin.setValue(value)

    def value(self) -> float | None:
        return self.spin.value() if self.check.isChecked() else None


class MonitorDialog(QDialog):
    def __init__(self, backend, instruments: list[dict], monitors: list[dict],
                 config: dict | None = None, instrument_id: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.backend = backend
        self.instruments = {i["id"]: i for i in instruments}
        self.monitors = monitors
        self.config = dict(config or {})
        self.setWindowTitle("Edit monitor" if config else "Add monitor")
        self.setMinimumWidth(560)
        c = self.config

        # --- measurement -------------------------------------------------------
        self.instrument_combo = QComboBox()
        for inst in instruments:
            self.instrument_combo.addItem(theme.dot_icon(theme.STATE_COLORS.get(inst["state"], theme.MUTED)),
                                          f"{inst['name']}  ({inst['kind']})", inst["id"])
        sel = c.get("instrument_id") or instrument_id
        if sel:
            self.instrument_combo.setCurrentIndex(max(0, self.instrument_combo.findData(sel)))
        self.preset_combo = QComboBox()
        self.query_edit = QLineEdit(c.get("query", ""))
        self.query_edit.setFont(theme.mono_font(10))
        self.query_edit.setPlaceholderText("SCPI query, e.g. MEAS:VOLT?")
        self.test_button = QPushButton("Test")
        self.test_button.setToolTip("Send the query once and show the answer")
        self.test_result = QLabel()
        self.test_result.setWordWrap(True)
        qrow = QHBoxLayout()
        qrow.addWidget(self.query_edit, 1)
        qrow.addWidget(self.test_button)
        self.field_spin = QSpinBox()
        self.field_spin.setRange(0, 1000)
        self.field_spin.setValue(int(c.get("field_index", 0)))
        self.field_spin.setToolTip("For comma separated answers: which field holds the value (0 = first)")
        self.scale_spin = _float_spin()
        self.scale_spin.setValue(float(c.get("scale", 1.0)))
        self.offset_spin = _float_spin()
        self.offset_spin.setValue(float(c.get("offset", 0.0)))
        math_row = QHBoxLayout()
        for label, w in (("Field", self.field_spin), ("× Scale", self.scale_spin), ("+ Offset", self.offset_spin)):
            math_row.addWidget(QLabel(label))
            math_row.addWidget(w, 1)

        meas = QGroupBox("Measurement")
        mf = QFormLayout(meas)
        mf.addRow("Instrument", self.instrument_combo)
        mf.addRow("Preset", self.preset_combo)
        mf.addRow("SCPI query", qrow)
        mf.addRow("", self.test_result)
        mf.addRow("Value", math_row)

        # --- sampling -----------------------------------------------------------
        self.rate_spin = QDoubleSpinBox()
        self.rate_spin.setDecimals(3)
        self.rate_spin.setRange(0.001, MAX_RATE_HZ)
        self.rate_spin.setSuffix(" Hz")
        self.rate_spin.setValue(float(c.get("rate_hz", 1.0)))
        self.period_label = QLabel()
        self.period_label.setProperty("muted", True)
        self.max_button = QPushButton("Max")
        self.max_button.setToolTip("Use the fastest rate the link allows")
        self.measure_button = QPushButton("Measure link")
        self.measure_button.setToolTip("Time a few queries to find the real maximum rate (connects if needed)")
        self.limit_label = QLabel()
        self.limit_label.setWordWrap(True)
        rrow = QHBoxLayout()
        rrow.addWidget(self.rate_spin, 1)
        rrow.addWidget(self.period_label)
        rrow.addWidget(self.max_button)
        rrow.addWidget(self.measure_button)
        self.history_spin = QSpinBox()
        self.history_spin.setRange(10, 1_000_000)
        self.history_spin.setSingleStep(1000)
        self.history_spin.setValue(int(c.get("history", 10000)))
        self.history_spin.setSuffix(" samples")
        self.history_spin.setToolTip("How many recent samples are kept for charts, histogram and export")

        samp = QGroupBox("Sampling")
        sf = QFormLayout(samp)
        sf.addRow("Sample rate", rrow)
        sf.addRow("", self.limit_label)
        sf.addRow("Keep last", self.history_spin)

        # --- display -------------------------------------------------------------
        self.name_edit = QLineEdit(c.get("name", ""))
        self.name_edit.setPlaceholderText("e.g. Output voltage")
        self.unit_combo = QComboBox()
        self.unit_combo.setEditable(True)
        self.unit_combo.addItems(COMMON_UNITS)
        self.unit_combo.setEditText(c.get("unit", ""))
        self.display_combo = QComboBox()
        for key, (label, _) in VIEW_TYPES.items():
            self.display_combo.addItem(label, key)
        self.display_combo.setCurrentIndex(max(0, self.display_combo.findData(c.get("display", "digital"))))
        self.digits_spin = QSpinBox()
        self.digits_spin.setRange(1, 10)
        self.digits_spin.setValue(int(c.get("digits", 5)))
        self.digits_spin.setToolTip("Significant digits shown")
        self.range_min = _OptionalValue("Min", c.get("range_min"))
        self.range_max = _OptionalValue("Max", c.get("range_max"))
        self.alarm_low = _OptionalValue("Low", c.get("alarm_low"))
        self.alarm_high = _OptionalValue("High", c.get("alarm_high"))
        disp = QGroupBox("Display")
        grid = QGridLayout(disp)
        grid.addWidget(QLabel("Name"), 0, 0)
        grid.addWidget(self.name_edit, 0, 1, 1, 3)
        def row(*widgets) -> QHBoxLayout:
            lay = QHBoxLayout()
            for w in widgets:
                lay.addWidget(QLabel(w) if isinstance(w, str) else w, 0 if isinstance(w, str) else 1)
            return lay

        grid.addWidget(QLabel("Unit"), 1, 0)
        grid.addLayout(row(self.unit_combo, "Digits", self.digits_spin), 1, 1, 1, 3)
        grid.addWidget(QLabel("Show as"), 2, 0)
        grid.addWidget(self.display_combo, 2, 1, 1, 3)
        grid.addWidget(QLabel("Scale range"), 3, 0)
        grid.addLayout(row(self.range_min, self.range_max), 3, 1, 1, 3)
        grid.addWidget(QLabel("Alarms"), 4, 0)
        grid.addLayout(row(self.alarm_low, self.alarm_high), 4, 1, 1, 3)
        hint = QLabel("Unchecked range = automatic. Alarms turn the reading red.")
        hint.setProperty("muted", True)
        grid.addWidget(hint, 5, 1, 1, 3)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setProperty("primary", True)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(meas)
        layout.addWidget(samp)
        layout.addWidget(disp)
        layout.addWidget(buttons)

        self._max_rate = MAX_RATE_HZ
        self.instrument_combo.currentIndexChanged.connect(self._instrument_changed)
        self.preset_combo.activated.connect(self._preset_chosen)
        self.test_button.clicked.connect(self._test)
        self.rate_spin.valueChanged.connect(self._update_period)
        self.max_button.clicked.connect(lambda: self.rate_spin.setValue(self._max_rate))
        self.measure_button.clicked.connect(self._measure)
        self.name_edit.textEdited.connect(lambda _: self.name_edit.setProperty("auto", False))
        self._instrument_changed()
        self._update_period()

    # ---- helpers ------------------------------------------------------------
    def _instrument(self) -> dict | None:
        return self.instruments.get(self.instrument_combo.currentData())

    def _instrument_changed(self) -> None:
        inst = self._instrument()
        self.preset_combo.clear()
        self.preset_combo.addItem("— choose a common query —", None)
        if inst:
            for label, query, unit in presets_for(inst.get("kind", "Other")):
                self.preset_combo.addItem(f"{label}   [{query}]", (label, query, unit))
            self._set_limit(inst.get("max_rate_hz", MAX_RATE_HZ), inst.get("rate_measured", False))

    def _set_limit(self, rate: float, measured: bool) -> None:
        inst = self._instrument() or {}
        others = [m for m in self.monitors if m.get("instrument_id") == inst.get("id")
                  and m.get("id") != self.config.get("id")]
        self._max_rate = max(0.001, round(float(rate) * 0.9, 3))  # keep 10 % margin
        self.rate_spin.setMaximum(self._max_rate)
        how = "measured" if measured else "estimated from the connection settings"
        text = f"Link limit ≈ {self._max_rate:g} samples/s ({how})."
        if others:
            text += f" Shared with {len(others)} other monitor(s) on this instrument."
        if not measured:
            text += " Use “Measure link” for the real value."
        self.limit_label.setText(text)
        self.limit_label.setStyleSheet(f"color: {theme.MUTED};")

    def _update_period(self) -> None:
        period = 1.0 / max(self.rate_spin.value(), 1e-9)
        self.period_label.setText(f"every {format_eng(period, 's', 3)}")

    def _preset_chosen(self) -> None:
        data = self.preset_combo.currentData()
        if not data:
            return
        label, query, unit = data
        self.query_edit.setText(query)
        self.unit_combo.setEditText(unit)
        if not self.name_edit.text().strip() or self.name_edit.property("auto"):
            self.name_edit.setText(label)
            self.name_edit.setProperty("auto", True)

    def _test(self) -> None:
        iid, query = self.instrument_combo.currentData(), self.query_edit.text().strip()
        if not iid or not query:
            return
        self.test_button.setEnabled(False)
        self.test_result.setText("Querying…")
        self.test_result.setStyleSheet(f"color: {theme.MUTED};")
        backend, inst = self.backend, self._instrument() or {}

        def call():
            if inst.get("state") != "connected":
                backend.connect(iid)
            return backend.query(iid, query)

        def done(answer: str) -> None:
            self.test_button.setEnabled(True)
            try:
                value = parse_value(answer, self.field_spin.value()) * self.scale_spin.value() + self.offset_spin.value()
                self.test_result.setText(f"✔ Answer: {answer!r}  →  {format_eng(value, self.unit_combo.currentText(), 6)}")
                self.test_result.setStyleSheet(f"color: {theme.GOOD};")
            except ValueError as exc:
                self.test_result.setText(f"⚠ Answer: {answer!r} — {exc}")
                self.test_result.setStyleSheet(f"color: {theme.WARN};")

        def failed(exc: Exception) -> None:
            self.test_button.setEnabled(True)
            self.test_result.setText(f"✖ {exc}")
            self.test_result.setStyleSheet(f"color: {theme.BAD};")

        run_async(call, done, failed)

    def _measure(self) -> None:
        iid = self.instrument_combo.currentData()
        query = self.query_edit.text().strip() or "*IDN?"
        if not iid:
            return
        self.measure_button.setEnabled(False)
        self.limit_label.setText("Measuring…")
        backend = self.backend

        def call():
            backend.connect(iid)
            return backend.measure_link(iid, query)

        def done(result: dict) -> None:
            self.measure_button.setEnabled(True)
            self._set_limit(result["max_rate_hz"], True)
            self.limit_label.setText(self.limit_label.text() + f"  Round-trip {format_eng(result['rtt'], 's', 3)}.")

        def failed(exc: Exception) -> None:
            self.measure_button.setEnabled(True)
            self.limit_label.setText(f"✖ {exc}")
            self.limit_label.setStyleSheet(f"color: {theme.BAD};")

        run_async(call, done, failed)

    def _accept(self) -> None:
        if not self.instrument_combo.currentData():
            QMessageBox.warning(self, "No instrument", "Add an instrument first.")
            return
        if not self.query_edit.text().strip():
            QMessageBox.warning(self, "Missing query", "Please enter the SCPI query to monitor.")
            self.query_edit.setFocus()
            return
        lo, hi = self.range_min.value(), self.range_max.value()
        if lo is not None and hi is not None and hi <= lo:
            QMessageBox.warning(self, "Invalid range", "The scale maximum must be greater than the minimum.")
            return
        self.accept()

    def result_config(self) -> dict:
        cfg = dict(self.config)
        cfg.update(
            instrument_id=self.instrument_combo.currentData(),
            query=self.query_edit.text().strip(),
            name=self.name_edit.text().strip(),
            unit=self.unit_combo.currentText().strip(),
            rate_hz=self.rate_spin.value(),
            display=self.display_combo.currentData(),
            scale=self.scale_spin.value(),
            offset=self.offset_spin.value(),
            field_index=self.field_spin.value(),
            digits=self.digits_spin.value(),
            range_min=self.range_min.value(),
            range_max=self.range_max.value(),
            alarm_low=self.alarm_low.value(),
            alarm_high=self.alarm_high.value(),
            history=self.history_spin.value(),
        )
        return cfg
