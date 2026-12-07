"""Main application window."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from PySide6.QtCore import QByteArray, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMdiArea,
    QMdiSubWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from benchy import APP_NAME, __version__
from benchy.core.backend import Backend
from benchy.core.paths import autosave_path
from benchy.remote.server import BackendServer, start_background_server, stop_background_server

from . import theme
from .async_call import run_async
from .console import ConsoleWidget
from .dialogs import InstrumentDialog, MonitorDialog, RemoteDialog, ShareDialog
from .dialogs.share_dialog import lan_address
from .explorer import Explorer
from .monitor_window import MonitorWindow

log = logging.getLogger(__name__)

QUICK_START = """<h3>Quick start</h3>
<ol>
<li><b>Add an instrument</b> (Ctrl+I): give it a name, pick the connection method
    (serial, Telnet, TCP socket or simulated) and press <i>Test connection</i>.</li>
<li><b>Add a monitor</b> (Ctrl+M): choose the instrument, pick a common query from
    <i>Preset</i> or type your own SCPI query, choose the sample rate and display.</li>
<li>Press <b>▶</b> on the monitor (or F5 to start all).</li>
</ol>
<p>Each monitor shows live statistics; switch display type from its header at any time.
Use the <b>SCPI console</b> (Ctrl+K) to send any command.
<b>File → Load demo</b> shows everything with simulated instruments.</p>
<p>Remote: on the lab PC choose <b>Remote → Share this computer</b> (or run
<code>benchy server</code>), then <b>Remote → Connect to server</b> here
(or <code>benchy client user@lab-pc</code>).</p>"""


class MainWindow(QMainWindow):
    def __init__(self, backend: Backend, local_backend: Backend | None = None) -> None:
        super().__init__()
        self.backend = backend
        self.local_backend = local_backend if local_backend is not None else backend
        self.setWindowTitle(APP_NAME)
        self.resize(1400, 860)

        self._instruments: dict[str, dict] = {}
        self._monitors: dict[str, dict] = {}
        self._windows: dict[str, tuple[QMdiSubWindow, MonitorWindow]] = {}
        self._cursors: dict[str, list[int]] = {}
        self._version = -1
        self._polling = False
        self._reloading = False
        self._transports_cache: list[dict] | None = None
        self._share_server: BackendServer | None = None

        self._build_ui()
        self._build_actions()
        self._restore_settings()
        self._update_backend_label()

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start(self._poll_interval())
        self._live_timer = QTimer(self)
        self._live_timer.timeout.connect(self._refresh_explorer_values)
        self._live_timer.start(300)
        self._update_welcome()

    # =====================================================================
    # UI construction
    # =====================================================================
    def _build_ui(self) -> None:
        self.mdi = QMdiArea()
        self.mdi.setBackground(theme.qbrush(theme.BG))
        self.mdi.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.mdi.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.mdi.subWindowActivated.connect(self._subwindow_activated)

        self.welcome = self._build_welcome()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.mdi)
        self.setCentralWidget(self.stack)

        self.explorer = Explorer()
        self.explorer.activated_item.connect(self._explorer_activated)
        self.explorer.context_menu.connect(self._explorer_menu)
        self.explorer.selection_changed_item.connect(self._update_action_states)
        self.explorer_dock = QDockWidget("Instruments", self)
        self.explorer_dock.setObjectName("explorer")
        self.explorer_dock.setWidget(self.explorer)
        self.explorer_dock.setMinimumWidth(260)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.explorer_dock)

        self.console = ConsoleWidget(lambda: self.backend)
        self.console_dock = QDockWidget("SCPI console", self)
        self.console_dock.setObjectName("console")
        self.console_dock.setWidget(self.console)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.console_dock)
        self.console_dock.hide()

        self.backend_label = QLabel()
        self.counts_label = QLabel()
        self.rate_label = QLabel()
        self.share_label = QLabel()
        self.share_label.setStyleSheet(f"color: {theme.ACCENT}; font-weight: bold;")
        self.share_label.hide()
        for w in (self.counts_label, self.rate_label, self.share_label, self.backend_label):
            self.statusBar().addPermanentWidget(w)

    def _build_welcome(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.addStretch(2)
        logo = QLabel()
        logo.setPixmap(theme.logo_pixmap(112))
        logo.setAlignment(Qt.AlignCenter)
        outer.addWidget(logo)
        title = QLabel(APP_NAME)
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(f"font-size: 34px; font-weight: bold; color: {theme.ACCENT};")
        sub = QLabel("Monitor and control your SCPI lab instruments")
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet(f"font-size: 15px; color: {theme.MUTED};")
        outer.addWidget(title)
        outer.addWidget(sub)
        outer.addSpacing(24)
        self.welcome_hint = QLabel()
        self.welcome_hint.setAlignment(Qt.AlignCenter)
        self.welcome_hint.setStyleSheet("font-size: 14px;")
        outer.addWidget(self.welcome_hint)
        outer.addSpacing(10)
        row = QHBoxLayout()
        row.addStretch()
        self.welcome_buttons: dict[str, QPushButton] = {}
        for key, text, slot in (
            ("instrument", "＋  Add instrument", lambda: self.add_instrument()),
            ("monitor", "＋  Add monitor", lambda: self.add_monitor()),
            ("demo", "★  Try the demo", lambda: self.load_demo()),
            ("open", "Open workspace…", lambda: self.open_workspace()),
            ("remote", "Connect to remote…", lambda: self.connect_remote()),
        ):
            b = QPushButton(text)
            b.setMinimumHeight(40)
            b.setMinimumWidth(170)
            b.clicked.connect(slot)
            row.addWidget(b)
            self.welcome_buttons[key] = b
        row.addStretch()
        outer.addLayout(row)
        outer.addStretch(3)
        return page

    def _act(self, text: str, slot: Callable, shortcut: str | QKeySequence | None = None,
             tip: str = "", glyph: str = "", color: str = theme.TEXT, shape: str = "") -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _=False: slot())
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if tip:
            action.setStatusTip(tip)
            action.setToolTip(f"{tip} ({QKeySequence(shortcut).toString()})" if shortcut else tip)
        if shape:
            action.setIcon(theme.shape_icon(shape, color))
        elif glyph:
            action.setIcon(theme.glyph_icon(glyph, color))
        return action

    def _build_actions(self) -> None:
        a = self.actions_ = {}
        a["new"] = self._act("&New workspace", self.new_workspace, QKeySequence.New, "Remove all instruments")
        a["open"] = self._act("&Open workspace…", self.open_workspace, QKeySequence.Open, "Load a workspace file")
        a["save"] = self._act("&Save workspace as…", self.save_workspace, QKeySequence.Save, "Save to a file")
        a["demo"] = self._act("Load &demo", self.load_demo, "Ctrl+D", "Simulated instruments, ready to play", "★", theme.WARN)
        a["export"] = self._act("&Export monitor data (CSV)…", self.export_selected, "Ctrl+E", "Save samples to CSV")
        a["quit"] = self._act("&Quit", self.close, QKeySequence.Quit)

        a["add_inst"] = self._act("&Add instrument…", self.add_instrument, "Ctrl+I", "Add an instrument", shape="plus", color=theme.ACCENT)
        a["edit_inst"] = self._act("&Edit instrument…", self.edit_instrument, None, "Edit the selected instrument", "✎")
        a["remove_inst"] = self._act("&Remove instrument", self.remove_instrument, None, "Remove the selected instrument", "✕", theme.BAD)
        a["connect"] = self._act("&Connect", self.connect_instrument, "Ctrl+L", "Connect the selected instrument", "⚡", theme.GOOD)
        a["disconnect"] = self._act("&Disconnect", self.disconnect_instrument, "Ctrl+Shift+L", "Disconnect the selected instrument", shape="power", color=theme.WARN)
        a["connect_all"] = self._act("Connect a&ll", self.connect_all, None, "Connect every instrument")
        a["console"] = self.console_dock.toggleViewAction()
        a["console"].setText("SCPI &console")
        a["console"].setShortcut(QKeySequence("Ctrl+K"))
        a["console"].setIcon(theme.glyph_icon("❯", theme.ACCENT))
        a["console"].setToolTip("Send SCPI commands by hand (Ctrl+K)")

        a["add_mon"] = self._act("&Add monitor…", self.add_monitor, "Ctrl+M", "Monitor a SCPI value", shape="gauge", color=theme.ACCENT)
        a["edit_mon"] = self._act("&Edit monitor…", self.edit_monitor, None, "Edit the selected monitor", "✎")
        a["remove_mon"] = self._act("&Remove monitor", self.remove_monitor, QKeySequence.Delete, "Remove the selected monitor", "✕", theme.BAD)
        a["start"] = self._act("&Start", lambda: self._monitor_cmd("start"), None, "Start the selected monitor", shape="play", color=theme.GOOD)
        a["stop"] = self._act("S&top", lambda: self._monitor_cmd("stop"), None, "Stop the selected monitor", shape="stop", color=theme.BAD)
        a["reset"] = self._act("&Reset statistics", lambda: self._monitor_cmd("reset"), "Ctrl+R", "Clear data and statistics", "↺")
        a["start_all"] = self._act("Start &all", self.start_all, "F5", "Start every monitor", shape="play_all", color=theme.GOOD)
        a["stop_all"] = self._act("Stop a&ll", self.stop_all, "F6", "Stop every monitor", shape="stop", color=theme.BAD)

        a["tile"] = self._act("&Tile windows", self.mdi.tileSubWindows, "Ctrl+T", "Arrange monitors in a grid", "▦")
        a["cascade"] = self._act("&Cascade windows", self.mdi.cascadeSubWindows)
        a["tabs"] = self._act("Show as ta&bs", self._toggle_tabs)
        a["tabs"].setCheckable(True)
        a["auto_arrange"] = self._act("Auto-&arrange new windows", lambda: None)
        a["auto_arrange"].setCheckable(True)
        a["auto_arrange"].setChecked(True)
        a["fullscreen"] = self._act("&Full screen", self._toggle_fullscreen, "F11")

        a["remote"] = self._act("&Connect to server…", self.connect_remote, "Ctrl+Shift+R", "Use instruments of another computer", "⇄", theme.ACCENT)
        a["local"] = self._act("&Back to local", self.back_to_local, None, "Disconnect from the remote server")
        a["share"] = self._act("&Share this computer…", self.toggle_share, None,
                               "Let Benchy on other computers use this computer's instruments")
        a["share"].setCheckable(True)
        a["server_info"] = self._act("&Backend info", self.show_backend_info)

        a["help"] = self._act("&Quick start", self.show_help, QKeySequence.HelpContents)
        a["about"] = self._act("&About", self.show_about)

        mb = self.menuBar()
        m = mb.addMenu("&File")
        for k in ("new", "open", "save", None, "demo", None, "export", None, "quit"):
            m.addSeparator() if k is None else m.addAction(a[k])
        m = mb.addMenu("&Instrument")
        for k in ("add_inst", "edit_inst", "remove_inst", None, "connect", "disconnect", "connect_all", None, "console"):
            m.addSeparator() if k is None else m.addAction(a[k])
        m = mb.addMenu("&Monitor")
        for k in ("add_mon", "edit_mon", "remove_mon", None, "start", "stop", "reset", None, "start_all", "stop_all"):
            m.addSeparator() if k is None else m.addAction(a[k])
        m = mb.addMenu("&View")
        for k in ("tile", "cascade", "tabs", "auto_arrange", None, "fullscreen"):
            m.addSeparator() if k is None else m.addAction(a[k])
        m.addSeparator()
        m.addAction(self.explorer_dock.toggleViewAction())
        m.addAction(a["console"])
        m = mb.addMenu("&Remote")
        for k in ("remote", "local", None, "share", None, "server_info"):
            m.addSeparator() if k is None else m.addAction(a[k])
        m = mb.addMenu("&Help")
        m.addAction(a["help"])
        m.addAction(a["about"])

        tb = self.addToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        for k in ("add_inst", "connect", "disconnect", None, "add_mon", "start_all", "stop_all", None,
                  "tile", "console", None, "demo", "remote"):
            tb.addSeparator() if k is None else tb.addAction(a[k])
        self._update_action_states()

    # =====================================================================
    # Selection helpers
    # =====================================================================
    def _selected_monitor(self) -> str | None:
        sel = self.explorer.selected()
        if sel and sel[0] == "monitor":
            return sel[1]
        sub = self.mdi.activeSubWindow()
        if sub is not None and isinstance(sub.widget(), MonitorWindow) and self.stack.currentWidget() is self.mdi:
            return sub.widget().monitor_id
        return None

    def _selected_instrument(self) -> str | None:
        sel = self.explorer.selected()
        if sel and sel[0] == "instrument":
            return sel[1]
        mid = self._selected_monitor()
        if mid and mid in self._monitors:
            return self._monitors[mid]["instrument_id"]
        if len(self._instruments) == 1:
            return next(iter(self._instruments))
        return None

    def _update_action_states(self) -> None:
        a = self.actions_
        inst = self._selected_instrument()
        mon = self._selected_monitor()
        state = self._instruments.get(inst, {}).get("state") if inst else None
        for k in ("edit_inst", "remove_inst"):
            a[k].setEnabled(inst is not None)
        a["connect"].setEnabled(inst is not None and state != "connected")
        a["disconnect"].setEnabled(inst is not None and state == "connected")
        for k in ("edit_mon", "remove_mon", "start", "stop", "reset", "export"):
            a[k].setEnabled(mon is not None)
        a["add_mon"].setEnabled(bool(self._instruments))
        has_mon = bool(self._monitors)
        a["start_all"].setEnabled(has_mon)
        a["stop_all"].setEnabled(has_mon)
        a["local"].setEnabled(self.backend is not self.local_backend)
        if inst:
            self.console.select_instrument(inst)

    # =====================================================================
    # Backend helpers
    # =====================================================================
    def _run(self, fn: Callable[[], Any], done: Callable[[Any], None] | None = None,
             busy: str = "", error_title: str = "Error") -> None:
        if busy:
            self.statusBar().showMessage(busy)

        def ok(result: Any) -> None:
            if busy:
                self.statusBar().clearMessage()
            if done:
                done(result)
            self._force_reload()

        def fail(exc: Exception) -> None:
            self.statusBar().clearMessage()
            log.warning("%s: %s", error_title, exc)
            QMessageBox.warning(self, error_title, str(exc))
            self._force_reload()

        run_async(fn, ok, fail)

    def _force_reload(self) -> None:
        self._version = -1

    def _poll_interval(self) -> int:
        return 50 if self.backend is self.local_backend else 100

    def _poll(self) -> None:
        if self._polling:
            return
        self._polling = True
        backend, cursors = self.backend, {k: list(v) for k, v in self._cursors.items()}
        run_async(lambda: backend.poll(cursors), lambda r: self._on_poll(backend, r), self._on_poll_error)

    def _on_poll_error(self, exc: Exception) -> None:
        self._polling = False
        self.statusBar().showMessage(f"Backend not reachable: {exc}", 3000)

    def _on_poll(self, backend: Backend, result: dict) -> None:
        self._polling = False
        if backend is not self.backend:
            return
        if result["version"] != self._version and not self._reloading:
            self._reload_structure(result["version"])
        for iid, status in result["instruments"].items():
            if iid in self._instruments:
                changed = self._instruments[iid].get("state") != status["state"]
                self._instruments[iid].update(status)
                self.explorer.update_instrument(iid, self._instruments[iid])
                if changed:
                    self._update_action_states()
        total_rate = 0.0
        running = 0
        for mid, entry in result["monitors"].items():
            total_rate += entry.get("rate", 0.0) or 0.0
            running += bool(entry.get("running"))
            pair = self._windows.get(mid)
            if pair is None:
                continue
            pair[1].ingest(entry)
            if "gen" in entry:
                self._cursors[mid] = [entry["gen"], entry["index"]]
            self._monitors[mid].update({k: entry[k] for k in ("running", "errors", "last_error", "rate") if k in entry})
        for _, window in self._windows.values():
            window.refresh()
        connected = sum(1 for i in self._instruments.values() if i.get("state") == "connected")
        self.counts_label.setText(f"{connected}/{len(self._instruments)} connected  •  {running}/{len(self._monitors)} running")
        self.rate_label.setText(f"{total_rate:.1f} samples/s")

    def _reload_structure(self, version: int) -> None:
        self._reloading = True
        backend = self.backend

        def fetch():
            return backend.instruments(), backend.monitors()

        def done(result) -> None:
            self._reloading = False
            if backend is self.backend:
                self._apply_structure(*result)
                self._version = version

        def failed(exc: Exception) -> None:
            self._reloading = False

        run_async(fetch, done, failed)

    def _apply_structure(self, instruments: list[dict], monitors: list[dict]) -> None:
        self._instruments = {i["id"]: i for i in instruments}
        self._monitors = {m["id"]: m for m in monitors}
        self.explorer.set_structure(instruments, monitors)
        self.console.set_instruments(instruments)

        added = 0
        for mid in list(self._windows):
            if mid not in self._monitors:
                sub, _ = self._windows.pop(mid)
                self._cursors.pop(mid, None)
                sub.close()
                sub.deleteLater()
        for mid, cfg in self._monitors.items():
            inst_name = self._instruments.get(cfg["instrument_id"], {}).get("name", "?")
            if mid in self._windows:
                self._windows[mid][1].apply_config(cfg, inst_name)
                continue
            window = MonitorWindow(cfg, inst_name)
            window.start_requested.connect(lambda m: self._monitor_cmd("start", m))
            window.stop_requested.connect(lambda m: self._monitor_cmd("stop", m))
            window.reset_requested.connect(lambda m: self._monitor_cmd("reset", m))
            window.edit_requested.connect(lambda m: self.edit_monitor(m))
            window.settings_changed.connect(self._monitor_settings_changed)
            sub = self.mdi.addSubWindow(window)
            sub.setWindowIcon(theme.shape_icon("gauge", theme.ACCENT))
            sub.setAttribute(Qt.WA_DeleteOnClose, False)
            sub.installEventFilter(self)
            sub.resize(520, 360)
            sub.show()
            self._windows[mid] = (sub, window)
            self._cursors[mid] = [-1, 0]
            added += 1
        if added and self.actions_["auto_arrange"].isChecked() and not self.actions_["tabs"].isChecked():
            QTimer.singleShot(0, self.mdi.tileSubWindows)
        self._update_welcome()
        self._update_action_states()

    def _update_welcome(self) -> None:
        has_inst, has_mon = bool(self._instruments), bool(self._monitors)
        self.stack.setCurrentWidget(self.mdi if has_mon else self.welcome)
        self.welcome_buttons["monitor"].setVisible(has_inst)
        self.welcome_buttons["monitor"].setProperty("primary", has_inst)
        self.welcome_buttons["instrument"].setProperty("primary", not has_inst)
        for b in self.welcome_buttons.values():
            b.style().unpolish(b)
            b.style().polish(b)
        self.welcome_hint.setText(
            "Next step: add a monitor to watch a value of your instrument." if has_inst
            else "Start by adding an instrument — or try the demo with simulated instruments.")

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        # Closing a monitor sub-window removes the monitor (after confirmation).
        if isinstance(obj, QMdiSubWindow) and event.type() == event.Type.Close:
            widget = obj.widget()
            if isinstance(widget, MonitorWindow) and widget.monitor_id in self._monitors:
                event.ignore()
                self.remove_monitor(widget.monitor_id)
                return True
        return super().eventFilter(obj, event)

    def _refresh_explorer_values(self) -> None:
        for mid, (_, window) in self._windows.items():
            cfg = self._monitors.get(mid)
            if cfg:
                self.explorer.update_monitor(mid, cfg, window.last_value(), cfg)

    def _subwindow_activated(self, sub: QMdiSubWindow | None) -> None:
        if sub is not None and isinstance(sub.widget(), MonitorWindow):
            self.explorer.blockSignals(True)
            self.explorer.select(sub.widget().monitor_id)
            self.explorer.blockSignals(False)
        self._update_action_states()

    def _monitor_settings_changed(self, monitor_id: str, changes: dict) -> None:
        """Save display settings changed in a monitor window (display type, scale…)."""
        cfg = self._monitors.get(monitor_id)
        if cfg:
            cfg.update(changes)
            cfg = {k: v for k, v in cfg.items() if k not in ("running", "errors", "last_error", "rate")}
            backend = self.backend
            run_async(lambda: backend.update_monitor(cfg))

    # =====================================================================
    # Explorer
    # =====================================================================
    def _explorer_activated(self, kind: str, item_id: str) -> None:
        if kind == "monitor" and item_id in self._windows:
            sub = self._windows[item_id][0]
            sub.showNormal()
            self.mdi.setActiveSubWindow(sub)
        elif kind == "instrument":
            state = self._instruments.get(item_id, {}).get("state")
            self.disconnect_instrument(item_id) if state == "connected" else self.connect_instrument(item_id)

    def _explorer_menu(self, kind: str, item_id: str, pos) -> None:
        a = self.actions_
        menu = QMenu(self)
        if kind == "instrument":
            for k in ("connect", "disconnect", None, "add_mon", "console", None, "edit_inst", "remove_inst"):
                menu.addSeparator() if k is None else menu.addAction(a[k])
        elif kind == "monitor":
            for k in ("start", "stop", "reset", None, "edit_mon", "export", None, "remove_mon"):
                menu.addSeparator() if k is None else menu.addAction(a[k])
        else:
            for k in ("add_inst", "add_mon", None, "demo"):
                menu.addSeparator() if k is None else menu.addAction(a[k])
        menu.exec(pos)

    # =====================================================================
    # Instrument actions
    # =====================================================================
    def _with_transports(self, then: Callable[[list[dict]], None]) -> None:
        backend = self.backend
        run_async(backend.transports, then, lambda exc: QMessageBox.warning(self, "Error", str(exc)))

    def add_instrument(self) -> None:
        def show(transports: list[dict]) -> None:
            dlg = InstrumentDialog(self.backend, transports, parent=self)
            if dlg.exec():
                cfg = dlg.result_config()
                backend = self.backend
                self._run(lambda: backend.add_instrument(cfg), lambda st: self._after_add_instrument(st),
                          error_title="Add instrument")
        self._with_transports(show)

    def _after_add_instrument(self, status: dict) -> None:
        self.statusBar().showMessage(f"Added {status['name']} — connecting…", 3000)
        self.connect_instrument(status["id"], quiet=True)

    def edit_instrument(self, instrument_id: str | None = None) -> None:
        iid = instrument_id or self._selected_instrument()
        if not iid or iid not in self._instruments:
            return
        cfg = {k: self._instruments[iid][k] for k in ("id", "name", "kind", "transport", "params", "init_commands")}

        def show(transports: list[dict]) -> None:
            dlg = InstrumentDialog(self.backend, transports, cfg, parent=self)
            if dlg.exec():
                new = dlg.result_config()
                backend = self.backend
                self._run(lambda: backend.update_instrument(new), error_title="Edit instrument")
        self._with_transports(show)

    def remove_instrument(self, instrument_id: str | None = None) -> None:
        iid = instrument_id or self._selected_instrument()
        if not iid or iid not in self._instruments:
            return
        name = self._instruments[iid]["name"]
        n = sum(1 for m in self._monitors.values() if m["instrument_id"] == iid)
        extra = f" and its {n} monitor(s)" if n else ""
        if QMessageBox.question(self, "Remove instrument", f"Remove '{name}'{extra}?") != QMessageBox.Yes:
            return
        backend = self.backend
        self._run(lambda: backend.remove_instrument(iid), error_title="Remove instrument")

    def connect_instrument(self, instrument_id: str | None = None, quiet: bool = False) -> None:
        iid = instrument_id or self._selected_instrument()
        if not iid:
            return
        backend = self.backend
        name = self._instruments.get(iid, {}).get("name", "instrument")

        def done(status: dict) -> None:
            self.statusBar().showMessage(f"{status['name']}: {status['idn']}", 6000)

        def fail(exc: Exception) -> None:
            self.statusBar().showMessage(f"Could not connect {name}: {exc}", 8000)
            if not quiet:
                QMessageBox.warning(self, "Connection failed", f"Could not connect '{name}':\n\n{exc}")
            self._force_reload()

        self.statusBar().showMessage(f"Connecting {name}…")
        run_async(lambda: backend.connect(iid), lambda st: (done(st), self._force_reload()), fail)

    def disconnect_instrument(self, instrument_id: str | None = None) -> None:
        iid = instrument_id or self._selected_instrument()
        if iid:
            backend = self.backend
            self._run(lambda: backend.disconnect(iid), error_title="Disconnect")

    def connect_all(self) -> None:
        for iid, inst in self._instruments.items():
            if inst.get("state") != "connected":
                self.connect_instrument(iid, quiet=True)

    # =====================================================================
    # Monitor actions
    # =====================================================================
    def _monitor_list(self) -> list[dict]:
        return list(self._monitors.values())

    def add_monitor(self, instrument_id: str | None = None) -> None:
        if not self._instruments:
            if QMessageBox.question(self, "No instruments", "Add an instrument first?") == QMessageBox.Yes:
                self.add_instrument()
            return
        dlg = MonitorDialog(self.backend, list(self._instruments.values()), self._monitor_list(),
                            instrument_id=instrument_id or self._selected_instrument(), parent=self)
        if dlg.exec():
            cfg = dlg.result_config()
            backend = self.backend

            def add_and_start():
                status = backend.add_monitor(cfg)
                backend.start_monitor(status["id"])
                return status

            self._run(add_and_start, error_title="Add monitor")

    def edit_monitor(self, monitor_id: str | None = None) -> None:
        mid = monitor_id or self._selected_monitor()
        if not mid or mid not in self._monitors:
            return
        cfg = {k: v for k, v in self._monitors[mid].items() if k not in ("running", "errors", "last_error", "rate")}
        dlg = MonitorDialog(self.backend, list(self._instruments.values()), self._monitor_list(), cfg, parent=self)
        if dlg.exec():
            new = dlg.result_config()
            backend = self.backend
            self._run(lambda: backend.update_monitor(new), error_title="Edit monitor")

    def remove_monitor(self, monitor_id: str | None = None) -> None:
        mid = monitor_id or self._selected_monitor()
        if not mid or mid not in self._monitors:
            return
        name = self._monitors[mid].get("name") or self._monitors[mid]["query"]
        if QMessageBox.question(self, "Remove monitor", f"Remove monitor '{name}'?") != QMessageBox.Yes:
            return
        backend = self.backend
        self._run(lambda: backend.remove_monitor(mid), error_title="Remove monitor")

    def _monitor_cmd(self, cmd: str, monitor_id: str | None = None) -> None:
        mid = monitor_id or self._selected_monitor()
        if not mid:
            return
        backend = self.backend
        fn = {"start": backend.start_monitor, "stop": backend.stop_monitor, "reset": backend.reset_monitor}[cmd]
        self._run(lambda: fn(mid), error_title=f"{cmd.title()} monitor")

    def start_all(self) -> None:
        backend = self.backend
        self._run(backend.start_all, busy="Starting all monitors…", error_title="Start all")

    def stop_all(self) -> None:
        backend = self.backend
        self._run(backend.stop_all, error_title="Stop all")

    def export_selected(self) -> None:
        mid = self._selected_monitor()
        if mid in self._windows:
            self._windows[mid][1].export_csv()

    # =====================================================================
    # Workspace
    # =====================================================================
    def new_workspace(self) -> None:
        if self._instruments and QMessageBox.question(
                self, "New workspace", "Remove all instruments and monitors?") != QMessageBox.Yes:
            return
        backend = self.backend
        self._run(lambda: backend.import_workspace({"instruments": [], "monitors": []}))

    def open_workspace(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open workspace", "", "Benchy workspace (*.json);;All files (*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Open workspace", f"Cannot read {path}:\n{exc}")
            return
        backend = self.backend
        self._run(lambda: backend.import_workspace(data), lambda _: self.statusBar().showMessage(
            f"Loaded {path} — connect the instruments to start", 6000), error_title="Open workspace")

    def save_workspace(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save workspace", "workspace.json", "Benchy workspace (*.json)")
        if not path:
            return
        backend = self.backend

        def write(data: dict) -> None:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
            self.statusBar().showMessage(f"Saved {path}", 4000)

        run_async(backend.export_workspace, write, lambda exc: QMessageBox.warning(self, "Save", str(exc)))

    def load_demo(self) -> None:
        if self._instruments and QMessageBox.question(
                self, "Load demo", "Replace the current workspace with the demo?") != QMessageBox.Yes:
            return
        backend = self.backend
        self._run(backend.load_demo, busy="Loading demo…", error_title="Demo")

    # =====================================================================
    # Remote
    # =====================================================================
    def connect_remote(self) -> None:
        dlg = RemoteDialog(self)
        if dlg.exec() and dlg.backend is not None:
            self.set_backend(dlg.backend)

    def back_to_local(self) -> None:
        if self.backend is not self.local_backend:
            old = self.backend
            self.set_backend(self.local_backend)
            run_async(old.close)

    def toggle_share(self) -> None:
        if self._share_server is not None:
            self.stop_sharing()
            return
        dlg = ShareDialog(self)
        if not (dlg.exec() and self.start_sharing(dlg.host, dlg.port, dlg.token)):
            self.actions_["share"].setChecked(False)

    def start_sharing(self, host: str, port: int, token: str | None = None) -> bool:
        """Serve this window's local instruments to other computers."""
        try:
            self._share_server = start_background_server(self.local_backend, host, port, token)
        except OSError as exc:
            QMessageBox.warning(self, "Share this computer",
                                f"Cannot listen on port {port}: {exc}\n\n"
                                "Another Benchy may already be sharing this computer. "
                                "Stop it or choose another port.")
            return False
        port = self._share_server.port
        if host == "127.0.0.1":
            text, tip = f"⇄ Shared via SSH, port {port}", "Clients connect through SSH to this computer"
        else:
            text, tip = f"⇄ Shared on {lan_address()}:{port}", "Clients connect directly with the token"
        self.share_label.setText(text)
        self.share_label.setToolTip(tip + ". Remote → Share this computer to stop.")
        self.share_label.show()
        self.actions_["share"].setChecked(True)
        self.statusBar().showMessage("Sharing this computer", 3000)
        return True

    def stop_sharing(self) -> None:
        server, self._share_server = self._share_server, None
        if server is not None:
            stop_background_server(server)
        self.share_label.hide()
        self.actions_["share"].setChecked(False)

    def set_backend(self, backend: Backend) -> None:
        for sub, _ in self._windows.values():
            sub.removeEventFilter(self)
            sub.close()
            sub.deleteLater()
        self._windows.clear()
        self._cursors.clear()
        self._instruments.clear()
        self._monitors.clear()
        self.explorer.set_structure([], [])
        self.backend = backend
        self._version = -1
        self._poll_timer.setInterval(self._poll_interval())
        self._update_backend_label()
        self._update_welcome()
        self._update_action_states()

    def _update_backend_label(self) -> None:
        def show(info: dict) -> None:
            if info.get("mode") == "remote":
                text = f"● Remote: {info.get('label') or info.get('host')}"
                color = theme.WARN
            else:
                text, color = "● Local", theme.GOOD
            self.backend_label.setText(text)
            self.backend_label.setStyleSheet(f"color: {color}; font-weight: bold;")
            self.backend_label.setToolTip(f"{info.get('host')} — {info.get('platform')}")
            self.setWindowTitle(APP_NAME if info.get("mode") != "remote" else f"{APP_NAME} — {text[2:]}")

        backend = self.backend
        run_async(backend.info, show)

    def show_backend_info(self) -> None:
        backend = self.backend

        def show(info: dict) -> None:
            text = "\n".join(f"{k}: {v}" for k, v in info.items())
            QMessageBox.information(self, "Backend", text)

        run_async(backend.info, show, lambda exc: QMessageBox.warning(self, "Backend", str(exc)))

    # =====================================================================
    # View / help
    # =====================================================================
    def _toggle_tabs(self) -> None:
        tabs = self.actions_["tabs"].isChecked()
        self.mdi.setViewMode(QMdiArea.TabbedView if tabs else QMdiArea.SubWindowView)
        if tabs:
            self.mdi.setTabsClosable(False)
            self.mdi.setTabsMovable(True)
        else:
            self.mdi.tileSubWindows()

    def _toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def show_help(self) -> None:
        QMessageBox.information(self, "Quick start", QUICK_START)

    def show_about(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(f"About {APP_NAME}")
        box.setIconPixmap(theme.logo_pixmap(96))
        box.setText(f"<h3>{APP_NAME} {__version__}</h3>"
                    "<p>Monitor and control SCPI instruments over serial, Telnet and LAN.</p>"
                    "<p>Python · PySide6 · pyqtgraph · pyserial</p>"
                    "<p>MIT license. Third-party licenses: see THIRD_PARTY_NOTICES.md.</p>")
        box.exec()

    # =====================================================================
    # Persistence
    # =====================================================================
    def _restore_settings(self) -> None:
        s = QSettings()
        geometry = s.value("window/geometry")
        state = s.value("window/state")
        if isinstance(geometry, QByteArray):
            self.restoreGeometry(geometry)
        if isinstance(state, QByteArray):
            self.restoreState(state)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._poll_timer.stop()
        self._live_timer.stop()
        s = QSettings()
        s.setValue("window/geometry", self.saveGeometry())
        s.setValue("window/state", self.saveState())
        try:
            data = self.local_backend.export_workspace()
            with open(autosave_path(), "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
        except Exception as exc:  # noqa: BLE001
            log.warning("Autosave failed: %s", exc)
        self.stop_sharing()
        if self.backend is not self.local_backend:
            self.backend.close()
        self.local_backend.close()
        super().closeEvent(event)
