"""GUI entry point."""

from __future__ import annotations

import json
import logging
import sys

from benchy import APP_NAME
from benchy.core.backend import Backend, LocalBackend
from benchy.core.paths import autosave_path

log = logging.getLogger(__name__)


def run_gui(remote: Backend | None = None, demo: bool = False, workspace: str | None = None) -> int:
    import pyqtgraph as pg
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    from . import theme
    from .main_window import MainWindow

    QCoreApplication.setOrganizationName("Benchy")
    QCoreApplication.setApplicationName(APP_NAME)
    app = QApplication.instance() or QApplication(sys.argv)
    theme.apply_theme(app)
    app.setWindowIcon(theme.app_icon())
    app.setDesktopFileName("benchy")  # Wayland matches the window to its icon by this name
    pg.setConfigOptions(antialias=True, background=theme.DISPLAY_BG, foreground=theme.MUTED)

    local = LocalBackend()
    try:
        if demo:
            (remote or local).load_demo()
        elif workspace:
            with open(workspace, encoding="utf-8") as fh:
                (remote or local).import_workspace(json.load(fh))
        elif autosave_path().exists():
            with open(autosave_path(), encoding="utf-8") as fh:
                local.import_workspace(json.load(fh))
    except Exception as exc:  # noqa: BLE001 - never refuse to start
        log.warning("Could not load workspace: %s", exc)

    window = MainWindow(remote or local, local_backend=local)
    window.show()
    return app.exec()
