"""Interactive SCPI console."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Callable

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from benchy.core.backend import Backend

from . import theme
from .async_call import run_async

QUICK = ["*IDN?", "*RST", "*CLS", "SYST:ERR?", "*OPC?"]

# Instrument kinds with an output (or a load's input) that can be switched:
# kind -> (button label, SCPI header). Standard SCPI: OUTP ON|OFF, OUTP?
SWITCHABLE = {
    "Power Supply": ("Output", "OUTP"),
    "Signal Generator": ("Output", "OUTP"),
    "Electronic Load": ("Input", "INP"),
}


class ConsoleWidget(QWidget):
    def __init__(self, backend: Callable[[], Backend], parent=None) -> None:
        super().__init__(parent)
        self._backend = backend
        self._history: list[str] = []
        self._hist_pos = 0
        self._kinds: dict[str, str] = {}

        self.instrument_combo = QComboBox()
        self.instrument_combo.setMinimumWidth(180)
        top = QHBoxLayout()
        top.addWidget(QLabel("Instrument"))
        top.addWidget(self.instrument_combo)
        for cmd in QUICK:
            b = QPushButton(cmd)
            b.setToolTip(f"Send {cmd}")
            b.clicked.connect(lambda _=False, c=cmd: self.send(c))
            top.addWidget(b)
        self.on_button = QPushButton("Output ON")
        self.off_button = QPushButton("Output OFF")
        for button, on, color in ((self.on_button, True, theme.GOOD), (self.off_button, False, theme.BAD)):
            button.setStyleSheet(f"color: {color}; font-weight: bold;")
            button.clicked.connect(lambda _=False, state=on: self.switch_output(state))
            top.addWidget(button)
        top.addStretch()
        clear = QPushButton("Clear")
        clear.clicked.connect(lambda: self.output.clear())
        top.addWidget(clear)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(theme.mono_font(10))
        self.output.setMaximumBlockCount(5000)

        self.input = QLineEdit()
        self.input.setFont(theme.mono_font(10))
        self.input.setPlaceholderText("Type a SCPI command and press Enter (commands with '?' are queries)  —  ↑/↓ history")
        self.input.returnPressed.connect(lambda: self.send(self.input.text()))
        self.input.installEventFilter(self)
        write_btn = QPushButton("Write")
        write_btn.setToolTip("Send without reading an answer")
        write_btn.clicked.connect(lambda: self.send(self.input.text(), force="write"))
        query_btn = QPushButton("Query")
        query_btn.setProperty("primary", True)
        query_btn.setToolTip("Send and read the answer")
        query_btn.clicked.connect(lambda: self.send(self.input.text(), force="query"))
        bottom = QHBoxLayout()
        bottom.addWidget(self.input, 1)
        bottom.addWidget(write_btn)
        bottom.addWidget(query_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(top)
        layout.addWidget(self.output, 1)
        layout.addLayout(bottom)
        self.instrument_combo.currentIndexChanged.connect(self._update_output_buttons)
        self._update_output_buttons()

    def set_instruments(self, instruments: list[dict]) -> None:
        current = self.instrument_combo.currentData()
        self.instrument_combo.blockSignals(True)
        self.instrument_combo.clear()
        self._kinds = {inst["id"]: inst.get("kind", "") for inst in instruments}
        for inst in instruments:
            self.instrument_combo.addItem(inst["name"], inst["id"])
        idx = self.instrument_combo.findData(current)
        self.instrument_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.instrument_combo.blockSignals(False)
        self._update_output_buttons()

    def _switchable(self) -> tuple[str, str] | None:
        return SWITCHABLE.get(self._kinds.get(self.instrument_combo.currentData(), ""))

    def _update_output_buttons(self) -> None:
        switch = self._switchable()
        for button, state in ((self.on_button, "ON"), (self.off_button, "OFF")):
            button.setVisible(switch is not None)
            if switch:
                label, header = switch
                button.setText(f"{label} {state}")
                button.setToolTip(f"Send {header} {state}, then read back {header}?")

    def switch_output(self, on: bool) -> None:
        """Switch the selected instrument's output (or a load's input) and read it back."""
        switch = self._switchable()
        iid = self.instrument_combo.currentData()
        if switch is None or not iid:
            return
        label, header = switch
        command = f"{header} {'ON' if on else 'OFF'}"
        name = self.instrument_combo.currentText()
        self._log(f"{name} → {command}", theme.ACCENT)
        backend = self._backend()

        def call():
            backend.write(iid, command)
            try:
                return backend.query(iid, f"{header}?").strip()
            except Exception:  # noqa: BLE001 - not every instrument answers the read-back
                return None

        def done(state):
            if state is None:
                return
            is_on = state.upper() in ("1", "ON")
            self._log(f"{name} ← {header}? {state}  ({label.lower()} is {'ON' if is_on else 'OFF'})",
                      theme.GOOD if is_on else theme.TEXT)

        run_async(call, done, lambda exc: self._log(f"✖ {exc}", theme.BAD))

    def select_instrument(self, instrument_id: str) -> None:
        idx = self.instrument_combo.findData(instrument_id)
        if idx >= 0:
            self.instrument_combo.setCurrentIndex(idx)

    def send(self, command: str, force: str = "") -> None:
        command = command.strip()
        if not command:
            return
        iid = self.instrument_combo.currentData()
        if not iid:
            self._log("No instrument selected", theme.BAD)
            return
        if not self._history or self._history[-1] != command:
            self._history.append(command)
        self._hist_pos = len(self._history)
        self.input.clear()
        is_query = force == "query" or (force != "write" and "?" in command)
        name = self.instrument_combo.currentText()
        self._log(f"{name} → {command}", theme.ACCENT)
        backend = self._backend()

        def call():
            if is_query:
                return backend.query(iid, command)
            backend.write(iid, command)
            return None

        def done(answer):
            if answer is not None:
                self._log(f"{name} ← {answer}", theme.TEXT)

        run_async(call, done, lambda exc: self._log(f"✖ {exc}", theme.BAD))

    def _log(self, text: str, color: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self.output.appendHtml(
            f'<span style="color:{theme.MUTED}">{stamp}</span>&nbsp;&nbsp;'
            f'<span style="color:{color}">{html.escape(text)}</span>'
        )

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.input and event.type() == QEvent.KeyPress and self._history:
            if event.key() == Qt.Key_Up:
                self._hist_pos = max(0, self._hist_pos - 1)
                self.input.setText(self._history[self._hist_pos])
                return True
            if event.key() == Qt.Key_Down:
                self._hist_pos = min(len(self._history), self._hist_pos + 1)
                self.input.setText(self._history[self._hist_pos] if self._hist_pos < len(self._history) else "")
                return True
        return super().eventFilter(obj, event)
