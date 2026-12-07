"""Add / edit an instrument: name, type and connection settings."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
)

from scpistudio.core.backend import Backend
from scpistudio.core.models import INSTRUMENT_KINDS

from .. import theme
from ..async_call import run_async
from .param_form import ParamForm


class InstrumentDialog(QDialog):
    def __init__(self, backend: Backend, transports: list[dict], config: dict | None = None, parent=None) -> None:
        super().__init__(parent)
        self.backend = backend
        self.config = dict(config or {})
        self.setWindowTitle("Edit instrument" if config else "Add instrument")
        self.setMinimumWidth(520)

        self.name_edit = QLineEdit(self.config.get("name", ""))
        self.name_edit.setPlaceholderText("e.g. Bench PSU")
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(INSTRUMENT_KINDS)
        self.kind_combo.setCurrentText(self.config.get("kind", "Other"))
        self.kind_combo.setToolTip("Used to suggest common SCPI queries")

        general = QGroupBox("Instrument")
        gform = QFormLayout(general)
        gform.addRow("Name", self.name_edit)
        gform.addRow("Type", self.kind_combo)

        self.transport_combo = QComboBox()
        refresh = QPushButton("↻")
        refresh.setToolTip("Refresh (e.g. re-scan serial ports)")
        refresh.setFixedWidth(36)
        refresh.clicked.connect(self._refresh_transports)
        self.transport_desc = QLabel()
        self.transport_desc.setProperty("muted", True)
        self.transport_desc.setWordWrap(True)
        self.forms = QStackedWidget()
        conn = QGroupBox("Connection")
        cl = QVBoxLayout(conn)
        row = QHBoxLayout()
        row.addWidget(QLabel("Method"))
        row.addWidget(self.transport_combo, 1)
        row.addWidget(refresh)
        cl.addLayout(row)
        cl.addWidget(self.transport_desc)
        cl.addWidget(self.forms)

        self.init_edit = QPlainTextEdit("\n".join(self.config.get("init_commands", [])))
        self.init_edit.setPlaceholderText("Optional, one per line, sent after connecting. e.g.\n*CLS\nSYST:REM")
        self.init_edit.setFont(theme.mono_font(10))
        self.init_edit.setFixedHeight(70)
        init_box = QGroupBox("Initialisation commands")
        QVBoxLayout(init_box).addWidget(self.init_edit)

        self.test_button = QPushButton("Test connection")
        self.test_button.clicked.connect(self._test)
        self.test_result = QLabel()
        self.test_result.setWordWrap(True)
        test_row = QHBoxLayout()
        test_row.addWidget(self.test_button)
        test_row.addWidget(self.test_result, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setProperty("primary", True)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(general)
        layout.addWidget(conn)
        layout.addWidget(init_box)
        layout.addLayout(test_row)
        layout.addWidget(buttons)

        self.transport_combo.currentIndexChanged.connect(self.forms.setCurrentIndex)
        self.transport_combo.currentIndexChanged.connect(self._update_desc)
        self._forms: dict[str, ParamForm] = {}
        self._transports: list[dict] = []
        self._build(transports, self.config.get("transport"), self.config.get("params", {}))

    def _build(self, transports: list[dict], selected: str | None, values: dict) -> None:
        self._transports = transports
        self.transport_combo.blockSignals(True)
        self.transport_combo.clear()
        while self.forms.count():
            w = self.forms.widget(0)
            self.forms.removeWidget(w)
            w.deleteLater()
        self._forms.clear()
        for t in transports:
            form = ParamForm(t["params"])
            if t["name"] == selected:
                form.set_values(values)
            self._forms[t["name"]] = form
            self.forms.addWidget(form)
            self.transport_combo.addItem(t["label"], t["name"])
        self.transport_combo.blockSignals(False)
        idx = max(0, self.transport_combo.findData(selected)) if selected else 0
        self.transport_combo.setCurrentIndex(idx)
        self.forms.setCurrentIndex(idx)
        self._update_desc()

    def _update_desc(self) -> None:
        idx = self.transport_combo.currentIndex()
        if 0 <= idx < len(self._transports):
            self.transport_desc.setText(self._transports[idx].get("description", ""))

    def _refresh_transports(self) -> None:
        name, values = self.transport_combo.currentData(), self._current_params()
        run_async(self.backend.transports, lambda ts: self._build(ts, name, values),
                  lambda exc: self._show_result(False, str(exc)))

    def _current_params(self) -> dict:
        form = self._forms.get(self.transport_combo.currentData())
        return form.values() if form else {}

    def _test(self) -> None:
        transport, params = self.transport_combo.currentData(), self._current_params()
        self.test_button.setEnabled(False)
        self.test_result.setText("Connecting…")
        self.test_result.setStyleSheet(f"color: {theme.MUTED};")

        def finish(ok: bool, text: str) -> None:
            self.test_button.setEnabled(True)
            self._show_result(ok, text)

        run_async(lambda: self.backend.test_connection(transport, params),
                  lambda idn: finish(True, idn), lambda exc: finish(False, str(exc)))

    def _show_result(self, ok: bool, text: str) -> None:
        self.test_result.setText(("✔ " if ok else "✖ ") + text)
        self.test_result.setStyleSheet(f"color: {theme.GOOD if ok else theme.BAD};")

    def _accept(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Missing name", "Please give the instrument a name.")
            self.name_edit.setFocus()
            return
        self.accept()

    def result_config(self) -> dict:
        cfg = dict(self.config)
        cfg.update(
            name=self.name_edit.text().strip(),
            kind=self.kind_combo.currentText(),
            transport=self.transport_combo.currentData(),
            params=self._current_params(),
            init_commands=[line for line in self.init_edit.toPlainText().splitlines() if line.strip()],
        )
        return cfg
