"""The Backend facade.

Every front-end (the GUI, the remote server) uses *only* this API. All
arguments and results are plain JSON types, so the very same API is served
over the network in server mode (see ``benchy.remote``).
"""

from __future__ import annotations

import logging
import math
import platform
import threading
import time
from abc import ABC, abstractmethod
from typing import Any

from benchy import __version__

from .acquisition import InstrumentWorker, MonitorRuntime
from .demo import demo_workspace
from .instrument import MAX_RATE_HZ, Instrument
from .models import InstrumentConfig, MonitorConfig
from .transports import TransportError, get_transport_class, transport_classes

log = logging.getLogger(__name__)

WORKSPACE_FORMAT = 1


class BackendError(Exception):
    """Invalid request (unknown id, bad configuration...)."""


class Backend(ABC):
    # ---- general ---------------------------------------------------------
    @abstractmethod
    def info(self) -> dict: """Host, platform and mode of the backend."""

    @abstractmethod
    def transports(self) -> list[dict]: """Available connection types and their parameters."""

    @abstractmethod
    def test_connection(self, transport: str, params: dict) -> str: """Open, ask *IDN?, close."""

    # ---- instruments -------------------------------------------------------
    @abstractmethod
    def instruments(self) -> list[dict]: ...

    @abstractmethod
    def add_instrument(self, config: dict) -> dict: ...

    @abstractmethod
    def update_instrument(self, config: dict) -> dict: ...

    @abstractmethod
    def remove_instrument(self, instrument_id: str) -> None: ...

    @abstractmethod
    def connect(self, instrument_id: str) -> dict: ...

    @abstractmethod
    def disconnect(self, instrument_id: str) -> dict: ...

    @abstractmethod
    def write(self, instrument_id: str, command: str) -> None: ...

    @abstractmethod
    def query(self, instrument_id: str, command: str) -> str: ...

    @abstractmethod
    def measure_link(self, instrument_id: str, command: str) -> dict:
        """Measure the query round-trip time -> {rtt, max_rate_hz, response}."""

    # ---- monitors -----------------------------------------------------------
    @abstractmethod
    def monitors(self) -> list[dict]: ...

    @abstractmethod
    def add_monitor(self, config: dict) -> dict: ...

    @abstractmethod
    def update_monitor(self, config: dict) -> dict: ...

    @abstractmethod
    def remove_monitor(self, monitor_id: str) -> None: ...

    @abstractmethod
    def start_monitor(self, monitor_id: str) -> None: ...

    @abstractmethod
    def stop_monitor(self, monitor_id: str) -> None: ...

    @abstractmethod
    def start_all(self) -> None: ...

    @abstractmethod
    def stop_all(self) -> None: ...

    @abstractmethod
    def reset_monitor(self, monitor_id: str) -> None: ...

    @abstractmethod
    def poll(self, cursors: dict[str, list[int]]) -> dict:
        """New samples since each cursor ``[generation, index]`` plus live status.

        Returns ``{"version": n, "instruments": {id: status}, "monitors": {id: {...}}}``.
        ``version`` changes whenever instruments/monitors are added, edited or removed.
        """

    # ---- workspace ----------------------------------------------------------
    @abstractmethod
    def export_workspace(self) -> dict: ...

    @abstractmethod
    def import_workspace(self, data: dict) -> None: ...

    @abstractmethod
    def load_demo(self) -> None: """Replace the workspace with simulated instruments and start them."""

    def close(self) -> None:
        """Release resources held by this client."""


class LocalBackend(Backend):
    """Runs instruments in this process."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._instruments: dict[str, Instrument] = {}
        self._workers: dict[str, InstrumentWorker] = {}
        self._monitors: dict[str, MonitorRuntime] = {}
        self._version = 0

    # ---- helpers -------------------------------------------------------------
    def _changed(self) -> None:
        self._version += 1

    def _inst(self, instrument_id: str) -> Instrument:
        try:
            return self._instruments[instrument_id]
        except KeyError:
            raise BackendError(f"Unknown instrument '{instrument_id}'") from None

    def _mon(self, monitor_id: str) -> MonitorRuntime:
        try:
            return self._monitors[monitor_id]
        except KeyError:
            raise BackendError(f"Unknown monitor '{monitor_id}'") from None

    def _monitors_of(self, instrument_id: str) -> list[MonitorRuntime]:
        return [m for m in list(self._monitors.values()) if m.config.instrument_id == instrument_id]

    @staticmethod
    def _monitor_status(m: MonitorRuntime) -> dict:
        return {**m.config.to_dict(), **m.status()}

    @staticmethod
    def _validate_monitor(cfg: MonitorConfig) -> MonitorConfig:
        if not cfg.query.strip():
            raise BackendError("The SCPI query is empty")
        cfg.rate_hz = min(max(float(cfg.rate_hz), 1e-4), MAX_RATE_HZ)
        cfg.history = int(min(max(cfg.history, 10), 1_000_000))
        if cfg.y_per_div is not None and not (math.isfinite(cfg.y_per_div) and cfg.y_per_div > 0):
            cfg.y_per_div = None
        cfg.y_center = float(cfg.y_center) if math.isfinite(cfg.y_center) else 0.0
        return cfg

    # ---- general ---------------------------------------------------------------
    def info(self) -> dict:
        return {"mode": "local", "host": platform.node(), "platform": platform.platform(),
                "python": platform.python_version(), "version": __version__}

    def transports(self) -> list[dict]:
        return [cls.describe() for cls in transport_classes()]

    def test_connection(self, transport: str, params: dict) -> str:
        inst = Instrument(InstrumentConfig(name="test", transport=transport, params=params))
        try:
            return inst.connect()
        finally:
            inst.disconnect()

    # ---- instruments ------------------------------------------------------------
    def instruments(self) -> list[dict]:
        out = []
        for inst in list(self._instruments.values()):
            status = inst.status()
            status["summary"] = get_transport_class(inst.config.transport).summary(inst.config.params) \
                if inst.config.transport else ""
            out.append(status)
        return out

    def add_instrument(self, config: dict) -> dict:
        cfg = InstrumentConfig.from_dict(config)
        get_transport_class(cfg.transport)  # validates the type
        with self._lock:
            if cfg.id in self._instruments:
                raise BackendError(f"Instrument id '{cfg.id}' already exists")
            inst = Instrument(cfg)
            self._instruments[cfg.id] = inst
            worker = InstrumentWorker(inst, lambda iid=cfg.id: self._monitors_of(iid))
            self._workers[cfg.id] = worker
            worker.start()
            self._changed()
        return inst.status()

    def update_instrument(self, config: dict) -> dict:
        cfg = InstrumentConfig.from_dict(config)
        get_transport_class(cfg.transport)
        with self._lock:
            inst = self._inst(cfg.id)
            old = inst.config
            link_changed = (old.transport, old.params, old.init_commands) != (cfg.transport, cfg.params, cfg.init_commands)
            if link_changed and inst.connected:
                for m in self._monitors_of(cfg.id):
                    m.running = False
                inst.disconnect()
            inst.config = cfg
            if link_changed:
                inst.measured_rtt = None
            self._changed()
        return inst.status()

    def remove_instrument(self, instrument_id: str) -> None:
        with self._lock:
            inst = self._inst(instrument_id)
            for m in self._monitors_of(instrument_id):
                del self._monitors[m.config.id]
            self._workers.pop(instrument_id).stop()
            inst.disconnect()
            del self._instruments[instrument_id]
            self._changed()

    def connect(self, instrument_id: str) -> dict:
        inst = self._inst(instrument_id)
        inst.connect()
        return inst.status()

    def disconnect(self, instrument_id: str) -> dict:
        inst = self._inst(instrument_id)
        for m in self._monitors_of(instrument_id):
            m.running = False
        inst.disconnect()
        return inst.status()

    def write(self, instrument_id: str, command: str) -> None:
        self._inst(instrument_id).write(command)

    def query(self, instrument_id: str, command: str) -> str:
        return self._inst(instrument_id).query(command)

    def measure_link(self, instrument_id: str, command: str) -> dict:
        inst = self._inst(instrument_id)
        rtt, answer = inst.measure_rtt(command or "*IDN?")
        rate, _ = inst.max_rate()
        return {"rtt": rtt, "max_rate_hz": rate, "response": answer}

    # ---- monitors -------------------------------------------------------------
    def monitors(self) -> list[dict]:
        return [self._monitor_status(m) for m in list(self._monitors.values())]

    def add_monitor(self, config: dict) -> dict:
        cfg = self._validate_monitor(MonitorConfig.from_dict(config))
        with self._lock:
            self._inst(cfg.instrument_id)
            if cfg.id in self._monitors:
                raise BackendError(f"Monitor id '{cfg.id}' already exists")
            mon = MonitorRuntime(cfg)
            self._monitors[cfg.id] = mon
            self._changed()
        return self._monitor_status(mon)

    def update_monitor(self, config: dict) -> dict:
        cfg = self._validate_monitor(MonitorConfig.from_dict(config))
        with self._lock:
            self._inst(cfg.instrument_id)
            mon = self._mon(cfg.id)
            old = mon.config
            mon.config = cfg
            mon.buffer.resize(cfg.history)
            if (old.instrument_id, old.query, old.scale, old.offset, old.field_index) != \
                    (cfg.instrument_id, cfg.query, cfg.scale, cfg.offset, cfg.field_index):
                mon.reset()  # it measures something else now
            if old.instrument_id != cfg.instrument_id:
                mon.running = False
            self._changed()
        return self._monitor_status(mon)

    def remove_monitor(self, monitor_id: str) -> None:
        with self._lock:
            self._mon(monitor_id).running = False
            del self._monitors[monitor_id]
            self._changed()

    def start_monitor(self, monitor_id: str) -> None:
        mon = self._mon(monitor_id)
        inst = self._inst(mon.config.instrument_id)
        if not inst.connected:
            inst.connect()
        mon.last_error = ""
        mon.next_due = time.monotonic()
        mon.running = True
        self._workers[inst.id].wake()

    def stop_monitor(self, monitor_id: str) -> None:
        self._mon(monitor_id).running = False

    def start_all(self) -> None:
        errors = []
        for mid in list(self._monitors):
            try:
                self.start_monitor(mid)
            except TransportError as exc:
                errors.append(str(exc))
        if errors:
            raise TransportError("; ".join(sorted(set(errors))))

    def stop_all(self) -> None:
        for m in list(self._monitors.values()):
            m.running = False

    def reset_monitor(self, monitor_id: str) -> None:
        self._mon(monitor_id).reset()

    def poll(self, cursors: dict[str, list[int]]) -> dict:
        monitors = {}
        for mid, mon in list(self._monitors.items()):
            entry = mon.status()
            if mid in cursors:
                gen, index = cursors[mid]
                g, n, ts, vs = mon.buffer.read(int(gen), int(index))
                entry.update(gen=g, index=n, t=ts, v=vs, stats=mon.stats.to_dict())
            monitors[mid] = entry
        instruments = {
            iid: {"state": i.state.value, "error": i.error, "idn": i.idn}
            for iid, i in list(self._instruments.items())
        }
        return {"version": self._version, "instruments": instruments, "monitors": monitors}

    # ---- workspace -------------------------------------------------------------
    def export_workspace(self) -> dict:
        return {
            "format": WORKSPACE_FORMAT,
            "app": "benchy",
            "instruments": [i.config.to_dict() for i in self._instruments.values()],
            "monitors": [m.config.to_dict() for m in self._monitors.values()],
        }

    def import_workspace(self, data: dict) -> None:
        if not isinstance(data, dict) or "instruments" not in data:
            raise BackendError("Not a Benchy workspace file")
        self.clear()
        for cfg in data.get("instruments", []):
            try:
                self.add_instrument(cfg)
            except (BackendError, TransportError) as exc:
                log.warning("Skipping instrument %s: %s", cfg.get("name"), exc)
        for cfg in data.get("monitors", []):
            try:
                self.add_monitor(cfg)
            except BackendError as exc:
                log.warning("Skipping monitor %s: %s", cfg.get("name"), exc)

    def load_demo(self) -> None:
        self.import_workspace(demo_workspace())
        for iid in list(self._instruments):
            self.connect(iid)
        self.start_all()

    def clear(self) -> None:
        for iid in list(self._instruments):
            self.remove_instrument(iid)

    def close(self) -> None:
        self.clear()
