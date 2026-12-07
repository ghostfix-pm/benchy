"""Connect the GUI to a Benchy server (over SSH or directly)."""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
)

from benchy.remote.client import RemoteBackend, connect_remote
from benchy.remote.protocol import DEFAULT_PORT

from .. import theme
from ..async_call import run_async


class RemoteDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Connect to a remote Benchy")
        self.setMinimumWidth(480)
        self.backend: RemoteBackend | None = None
        s = QSettings()

        self.ssh_radio = QRadioButton("Through SSH (recommended)")
        self.direct_radio = QRadioButton("Direct TCP (trusted network or existing tunnel)")
        self.ssh_radio.setChecked(s.value("remote/mode", "ssh") == "ssh")
        self.direct_radio.setChecked(not self.ssh_radio.isChecked())

        self.target_edit = QLineEdit(s.value("remote/target", ""))
        self.target_edit.setPlaceholderText("user@lab-pc")
        self.ssh_port = QSpinBox()
        self.ssh_port.setRange(1, 65535)
        self.ssh_port.setValue(int(s.value("remote/ssh_port", 22)))
        self.start_server = QCheckBox("Start Benchy on the remote computer if it is not sharing already")
        self.start_server.setToolTip("Checked: uses the Benchy sharing that computer, or starts one for\n"
                                     "this session. Unchecked: only connects to a Benchy already sharing.")
        self.start_server.setChecked(s.value("remote/start_server", "true") == "true")
        self.remote_cmd = QLineEdit(s.value("remote/command", "benchy"))
        self.remote_cmd.setToolTip("Command that runs Benchy on the remote computer,\n"
                                   "e.g. ~/benchy/.venv/bin/benchy")
        self.ssh_box = QGroupBox("SSH")
        f = QFormLayout(self.ssh_box)
        f.addRow("Target", self.target_edit)
        f.addRow("SSH port", self.ssh_port)
        f.addRow("", self.start_server)
        f.addRow("Remote command", self.remote_cmd)

        self.host_edit = QLineEdit(s.value("remote/host", "127.0.0.1"))
        self.direct_box = QGroupBox("Direct")
        QFormLayout(self.direct_box).addRow("Host", self.host_edit)

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(int(s.value("remote/port", DEFAULT_PORT)))
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.Password)
        self.token_edit.setPlaceholderText("only if the server was started with --token")
        common = QFormLayout()
        common.addRow("Server port", self.port_spin)
        common.addRow("Token", self.token_edit)

        note = QLabel("Use SSH keys (ssh-copy-id) so no password prompt is needed. "
                      "Benchy must be installed on the remote computer.")
        note.setWordWrap(True)
        note.setProperty("muted", True)
        self.status = QLabel()
        self.status.setWordWrap(True)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Connect")
        self.buttons.button(QDialogButtonBox.Ok).setProperty("primary", True)
        self.buttons.accepted.connect(self._connect)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.ssh_radio)
        layout.addWidget(self.ssh_box)
        layout.addWidget(self.direct_radio)
        layout.addWidget(self.direct_box)
        layout.addLayout(common)
        layout.addWidget(note)
        layout.addWidget(self.status)
        layout.addWidget(self.buttons)
        self.ssh_radio.toggled.connect(self._mode_changed)
        self._mode_changed()

    def _mode_changed(self) -> None:
        ssh = self.ssh_radio.isChecked()
        self.ssh_box.setEnabled(ssh)
        self.direct_box.setEnabled(not ssh)

    def _connect(self) -> None:
        ssh = self.ssh_radio.isChecked()
        if ssh and not self.target_edit.text().strip():
            self.status.setText("Enter the SSH target, e.g. user@lab-pc")
            return
        s = QSettings()
        s.setValue("remote/mode", "ssh" if ssh else "direct")
        s.setValue("remote/target", self.target_edit.text().strip())
        s.setValue("remote/ssh_port", self.ssh_port.value())
        s.setValue("remote/start_server", "true" if self.start_server.isChecked() else "false")
        s.setValue("remote/command", self.remote_cmd.text().strip())
        s.setValue("remote/host", self.host_edit.text().strip())
        s.setValue("remote/port", self.port_spin.value())

        kwargs = dict(
            target=self.target_edit.text().strip() if ssh else "",
            host=self.host_edit.text().strip(),
            port=self.port_spin.value(),
            ssh_port=self.ssh_port.value(),
            start_server=self.start_server.isChecked(),
            remote_command=self.remote_cmd.text().strip() or "benchy",
            token=self.token_edit.text() or None,
        )
        self.buttons.setEnabled(False)
        self.status.setText("Connecting…")
        self.status.setStyleSheet(f"color: {theme.MUTED};")

        def done(backend: RemoteBackend) -> None:
            self.backend = backend
            self.accept()

        def failed(exc: Exception) -> None:
            self.buttons.setEnabled(True)
            self.status.setText(f"✖ {exc}")
            self.status.setStyleSheet(f"color: {theme.BAD};")

        run_async(lambda: connect_remote(**kwargs), done, failed)
