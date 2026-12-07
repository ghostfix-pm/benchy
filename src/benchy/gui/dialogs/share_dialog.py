"""Share this computer's instruments with Benchy on other computers."""

from __future__ import annotations

import secrets
import socket

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
)

from benchy.remote.protocol import DEFAULT_PORT


def lan_address() -> str:
    """This computer's address on the local network (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # UDP connect only picks the route
            return s.getsockname()[0]
    except OSError:
        return socket.gethostname()


class ShareDialog(QDialog):
    """Asks how to share; the caller starts the server with ``host``, ``port`` and ``token``."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Share this computer")
        self.setMinimumWidth(480)
        s = QSettings()

        intro = QLabel("Benchy on other computers can use this computer's instruments with "
                       "<b>Remote → Connect to server…</b>. Everyone sees and controls "
                       "the same instruments and monitors.")
        intro.setWordWrap(True)

        self.ssh_radio = QRadioButton("Through SSH only (recommended)")
        self.ssh_radio.setToolTip("Listens on 127.0.0.1. Clients connect with the SSH option.\n"
                                  "This computer needs an SSH server.")
        self.lan_radio = QRadioButton("Local network (no SSH needed, token required)")
        self.lan_radio.setToolTip("Listens on all network interfaces. Clients connect with the\n"
                                  "Direct option and the token. Traffic is not encrypted.")
        self.lan_radio.setChecked(s.value("share/lan", "false") == "true")
        self.ssh_radio.setChecked(not self.lan_radio.isChecked())

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(int(s.value("share/port", DEFAULT_PORT)))
        self.token_edit = QLineEdit(s.value("share/token", "") or secrets.token_urlsafe(9))
        self.new_token = new_token = QPushButton("New")
        new_token.clicked.connect(lambda: self.token_edit.setText(secrets.token_urlsafe(9)))
        token_row = QHBoxLayout()
        token_row.addWidget(self.token_edit)
        token_row.addWidget(new_token)
        form = QFormLayout()
        form.addRow("Port", self.port_spin)
        form.addRow("Token", token_row)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setProperty("muted", True)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Share")
        buttons.button(QDialogButtonBox.Ok).setProperty("primary", True)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.ssh_radio)
        layout.addWidget(self.lan_radio)
        layout.addLayout(form)
        layout.addWidget(self.hint)
        layout.addWidget(buttons)
        self.lan_radio.toggled.connect(self._update)
        self.port_spin.valueChanged.connect(self._update)
        self._update()

    @property
    def lan(self) -> bool:
        return self.lan_radio.isChecked()

    @property
    def host(self) -> str:
        return "0.0.0.0" if self.lan else "127.0.0.1"

    @property
    def port(self) -> int:
        return self.port_spin.value()

    @property
    def token(self) -> str | None:
        return self.token_edit.text().strip() or None

    def _update(self) -> None:
        self.token_edit.setEnabled(self.lan)
        self.new_token.setEnabled(self.lan)
        if self.lan:
            self.hint.setText(f"On the other computer choose <b>Direct TCP</b>, host "
                              f"<b>{lan_address()}</b>, port {self.port} and this token. "
                              "Your firewall may ask to allow Benchy (Python) on the network.")
        else:
            self.hint.setText("On the other computer choose <b>Through SSH</b> with this computer "
                              f"as target (user@{socket.gethostname()}) and port {self.port}. "
                              "No token is needed: SSH already checks who connects.")

    def _accept(self) -> None:
        if self.lan and not self.token:
            self.hint.setText("A token is required when sharing on the local network.")
            return
        s = QSettings()
        s.setValue("share/lan", "true" if self.lan else "false")
        s.setValue("share/port", self.port)
        s.setValue("share/token", self.token_edit.text().strip())
        self.accept()
