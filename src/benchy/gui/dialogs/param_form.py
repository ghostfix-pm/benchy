"""A form generated from a transport's parameter description."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QLineEdit, QSpinBox, QWidget


class ParamForm(QWidget):
    def __init__(self, params: list[dict], parent=None) -> None:
        super().__init__(parent)
        self._params = params
        self._widgets: dict[str, QWidget] = {}
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        for p in params:
            widget = self._make(p)
            if p.get("help"):
                widget.setToolTip(p["help"])
            self._widgets[p["name"]] = widget
            form.addRow(p["label"], widget)
        self.set_values({p["name"]: p.get("default") for p in params})

    @staticmethod
    def _make(p: dict) -> QWidget:
        if p.get("choices") is not None:
            combo = QComboBox()
            combo.setEditable(bool(p.get("editable")))
            for choice in p["choices"]:
                combo.addItem(str(choice), choice)
            return combo
        kind = p.get("kind")
        if kind == "bool":
            return QCheckBox()
        if kind == "int":
            spin = QSpinBox()
            spin.setRange(int(p.get("minimum") or 0), int(p.get("maximum") or 2_000_000_000))
            return spin
        if kind == "float":
            dspin = QDoubleSpinBox()
            dspin.setDecimals(3)
            dspin.setRange(float(p.get("minimum") or 0.0), float(p.get("maximum") or 1e9))
            return dspin
        return QLineEdit()

    def set_values(self, values: dict[str, Any]) -> None:
        for p in self._params:
            if p["name"] not in values or values[p["name"]] is None:
                continue
            value, w = values[p["name"]], self._widgets[p["name"]]
            if isinstance(w, QComboBox):
                idx = w.findText(str(value))
                if idx >= 0:
                    w.setCurrentIndex(idx)
                elif w.isEditable():
                    w.setEditText(str(value))
            elif isinstance(w, QCheckBox):
                w.setChecked(bool(value))
            elif isinstance(w, QSpinBox):
                w.setValue(int(float(value)))
            elif isinstance(w, QDoubleSpinBox):
                w.setValue(float(value))
            elif isinstance(w, QLineEdit):
                w.setText(str(value))

    def values(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for p in self._params:
            w = self._widgets[p["name"]]
            if isinstance(w, QComboBox):
                text = w.currentText()
                value: Any = text
                if p.get("kind") == "int":
                    value = int(float(text)) if text.strip() else p.get("default")
                elif p.get("kind") == "float":
                    value = float(text) if text.strip() else p.get("default")
            elif isinstance(w, QCheckBox):
                value = w.isChecked()
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                value = w.value()
            else:
                value = w.text()
            out[p["name"]] = value
        return out
