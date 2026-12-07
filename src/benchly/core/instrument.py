"""A connected instrument: configuration + transport + thread-safe I/O."""

from __future__ import annotations

import logging
import statistics
import threading
import time
from typing import Callable, TypeVar

from .models import ConnectionState, InstrumentConfig
from .transports import (
    NotConnectedError,
    Transport,
    TransportClosed,
    TransportError,
    TransportTimeout,
    create_transport,
)

log = logging.getLogger(__name__)
T = TypeVar("T")

MAX_RATE_HZ = 1000.0


class Instrument:
    def __init__(self, config: InstrumentConfig) -> None:
        self.config = config
        self.state = ConnectionState.DISCONNECTED
        self.idn = ""
        self.error = ""
        self.measured_rtt: float | None = None
        self._transport: Transport | None = None
        self._lock = threading.RLock()

    @property
    def id(self) -> str:
        return self.config.id

    @property
    def connected(self) -> bool:
        return self.state == ConnectionState.CONNECTED

    # ---- connection -------------------------------------------------------
    def connect(self) -> str:
        with self._lock:
            if self.connected:
                return self.idn
            self.state, self.error = ConnectionState.CONNECTING, ""
            transport: Transport | None = None
            try:
                transport = create_transport(self.config.transport, self.config.params)
                transport.open()
                for cmd in self.config.init_commands:
                    cmd = cmd.strip()
                    if not cmd or cmd.startswith("#"):
                        continue
                    transport.query(cmd) if cmd.endswith("?") else transport.write(cmd)
                try:
                    self.idn = transport.query("*IDN?")
                except TransportTimeout:
                    self.idn = "(no answer to *IDN?)"
            except Exception as exc:
                if transport is not None:
                    transport.close()
                self.state = ConnectionState.ERROR
                self.error = str(exc) or exc.__class__.__name__
                log.warning("Connect %s failed: %s", self.config.name, self.error)
                raise TransportError(self.error) from exc
            self._transport = transport
            self.state = ConnectionState.CONNECTED
            self.measured_rtt = None
            log.info("Connected %s: %s", self.config.name, self.idn)
            return self.idn

    def disconnect(self) -> None:
        with self._lock:
            if self._transport is not None:
                try:
                    self._transport.close()
                except Exception:  # noqa: BLE001
                    pass
            self._transport = None
            self.state, self.error = ConnectionState.DISCONNECTED, ""

    # ---- I/O ----------------------------------------------------------------
    def _io(self, action: Callable[[Transport], T]) -> T:
        with self._lock:
            if self._transport is None:
                raise NotConnectedError(f"'{self.config.name}' is not connected")
            try:
                return action(self._transport)
            except TransportClosed as exc:
                self._lost(exc)
                raise
            except OSError as exc:
                self._lost(exc)
                raise TransportClosed(str(exc)) from exc

    def _lost(self, exc: Exception) -> None:
        log.warning("Link to %s lost: %s", self.config.name, exc)
        try:
            self._transport.close()  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
        self._transport = None
        self.state, self.error = ConnectionState.ERROR, f"Link lost: {exc}"

    def write(self, command: str) -> None:
        self._io(lambda t: t.write(command))

    def query(self, command: str, timeout: float | None = None) -> str:
        return self._io(lambda t: t.query(command, timeout))

    # ---- speed --------------------------------------------------------------
    def measure_rtt(self, command: str = "*IDN?", samples: int = 8) -> tuple[float, str]:
        """Median round-trip time of ``command`` in seconds (and last answer)."""
        times, answer = [], ""
        for _ in range(max(1, samples)):
            t0 = time.perf_counter()
            answer = self.query(command)
            times.append(time.perf_counter() - t0)
        self.measured_rtt = statistics.median(times)
        return self.measured_rtt, answer

    def max_rate(self) -> tuple[float, bool]:
        """(max samples/s for this link, True if measured else estimated)."""
        if self.measured_rtt:
            return min(MAX_RATE_HZ, 1.0 / self.measured_rtt), True
        try:
            transport = self._transport or create_transport(self.config.transport, self.config.params)
            estimate = transport.estimate_query_time()
        except Exception:  # noqa: BLE001
            estimate = 0.01
        return min(MAX_RATE_HZ, 1.0 / max(estimate, 1e-6)), False

    def status(self) -> dict:
        rate, measured = self.max_rate()
        return {
            **self.config.to_dict(),
            "state": self.state.value,
            "idn": self.idn,
            "error": self.error,
            "max_rate_hz": rate,
            "rate_measured": measured,
        }
