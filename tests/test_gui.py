"""Smoke tests of the GUI (runs headless with QT_QPA_PLATFORM=offscreen)."""

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    QCoreApplication.setOrganizationName("SCPIStudioTests")
    QCoreApplication.setApplicationName("tests")
    application = QApplication.instance() or QApplication([])
    from scpistudio.gui import theme

    theme.apply_theme(application)
    return application


def pump(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def test_main_window_demo(app, backend):
    from scpistudio.gui.main_window import MainWindow
    from scpistudio.gui.views import VIEW_TYPES

    window = MainWindow(backend)
    window.show()
    assert window.stack.currentWidget() is window.welcome
    backend.load_demo()
    pump(app, 2.0)
    assert len(window._windows) == len(backend.monitors())
    assert window.stack.currentWidget() is window.mdi
    _, monitor_window = next(iter(window._windows.values()))
    assert len(monitor_window._t) > 0
    # every display type can render live data
    for key in VIEW_TYPES:
        monitor_window.display_combo.setCurrentIndex(monitor_window.display_combo.findData(key))
        pump(app, 0.2)
        monitor_window.grab()
    pump(app, 0.3)
    assert backend.monitors()[0]["display"] == list(VIEW_TYPES)[-1]
    window.close()


def test_dialogs_build_configs(app, backend):
    from scpistudio.gui.dialogs import InstrumentDialog, MonitorDialog

    dlg = InstrumentDialog(backend, backend.transports())
    dlg.name_edit.setText("My scope")
    dlg.transport_combo.setCurrentIndex(dlg.transport_combo.findData("tcp"))
    cfg = dlg.result_config()
    assert cfg["transport"] == "tcp" and cfg["params"]["port"] == 5025 and cfg["name"] == "My scope"

    inst = backend.add_instrument({"name": "PSU", "kind": "Power Supply", "transport": "sim",
                                   "params": {"model": "PSU", "latency_ms": 10}})
    mdlg = MonitorDialog(backend, backend.instruments(), [])
    mdlg.preset_combo.setCurrentIndex(1)
    mdlg._preset_chosen()
    mdlg.rate_spin.setValue(10_000)  # clamped by the link limit
    cfg = mdlg.result_config()
    assert cfg["instrument_id"] == inst["id"]
    assert cfg["query"] == "MEAS:VOLT?" and cfg["unit"] == "V"
    assert cfg["rate_hz"] < 100
