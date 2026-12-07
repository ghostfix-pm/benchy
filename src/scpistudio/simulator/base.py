"""Base class for simulated instruments."""

from __future__ import annotations

import math
import random
import re
import threading
import time
from collections import deque

from .scpi import ScpiParser, UnknownCommand

_NUM = re.compile(r"^([-+]?(?:\d+\.?\d*|\.\d+)(?:E[-+]?\d+)?)\s*([A-Z]*)$")
_MULT = {"": 1, "K": 1e3, "M": 1e-3, "MA": 1e6, "G": 1e9, "U": 1e-6, "N": 1e-9, "P": 1e-12}
_UNITS = ("HZ", "OHM", "DBM", "V", "A", "S", "W")


def parse_number(arg: str) -> float:
    """Parse SCPI numeric arguments such as ``1.5``, ``10KHZ``, ``2.5MHZ``, ``100mV``."""
    text = arg.strip().strip('"').upper()
    match = _NUM.match(text)
    if not match:
        raise ValueError(arg)
    value, suffix = float(match.group(1)), match.group(2)
    if suffix == "MHZ":
        return value * 1e6
    for unit in _UNITS:
        if suffix.endswith(unit):
            suffix = suffix[: -len(unit)]
            break
    if suffix not in _MULT:
        raise ValueError(arg)
    return value * _MULT[suffix]


def parse_bool(arg: str) -> bool:
    text = arg.strip().upper()
    if text in ("1", "ON", "TRUE"):
        return True
    if text in ("0", "OFF", "FALSE"):
        return False
    raise ValueError(arg)


def fmt(value: float) -> str:
    return f"{value:+.6E}"


class SimInstrument:
    key = "SIM"
    kind = "Other"
    manufacturer = "SCPI-Studio"
    model = "SIM"
    description = ""

    def __init__(self) -> None:
        self.parser = ScpiParser()
        self.errors: deque[str] = deque(maxlen=20)
        self._t0 = time.monotonic()
        self._rng = random.Random()
        self._lock = threading.Lock()
        self.serial = f"SIM{self._rng.randint(100000, 999999)}"
        p = self.parser
        p.add("*IDN?", lambda a, n: f"{self.manufacturer},{self.model},{self.serial},1.0.0")
        p.add("*RST", lambda a, n: self.reset())
        p.add("*CLS", lambda a, n: self.errors.clear())
        p.add("*OPC?", lambda a, n: "1")
        p.add("*OPC", lambda a, n: None)
        p.add("*WAI", lambda a, n: None)
        p.add("*ESR?", lambda a, n: "0")
        p.add("*STB?", lambda a, n: "0")
        p.add("*TST?", lambda a, n: "0")
        p.add("SYSTem:ERRor[:NEXT]?", lambda a, n: self.errors.popleft() if self.errors else '+0,"No error"')
        p.add("SYSTem:VERSion?", lambda a, n: "1999.0")
        self.reset()
        self.setup(p)

    # ---- to override ----------------------------------------------------
    def reset(self) -> None:
        pass

    def setup(self, p: ScpiParser) -> None:
        pass

    # ---- public ----------------------------------------------------------
    def handle(self, line: str) -> str | None:
        """Process one line; return the response or ``None`` (no answer)."""
        with self._lock:
            try:
                responses = self.parser.dispatch(line)
            except UnknownCommand:
                self.errors.append('-113,"Undefined header"')
                return None
            except (ValueError, IndexError, KeyError):
                self.errors.append('-224,"Illegal parameter value"')
                return None
        return ";".join(responses) if responses else None

    # ---- signal helpers ------------------------------------------------
    def t(self) -> float:
        return time.monotonic() - self._t0

    def noise(self, sigma: float) -> float:
        return self._rng.gauss(0.0, sigma)

    def wander(self, amplitude: float, period: float, phase: float = 0.0) -> float:
        return amplitude * math.sin(2 * math.pi * self.t() / period + phase)

    def spike(self, size: float, probability: float = 0.003) -> float:
        return self._rng.choice((-size, size)) if self._rng.random() < probability else 0.0

    @staticmethod
    def channel(args: list[str], default: int) -> int:
        """Extract a channel number from args like ``CH2``, ``CHANnel1``, ``OUT2``, ``@2``."""
        for arg in args:
            match = re.search(r"(?:CH\w*|OUT\w*|@|SOUR\w*)\s*(\d+)", arg, re.IGNORECASE)
            if match:
                return int(match.group(1))
        return default
