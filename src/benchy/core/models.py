"""Plain data models shared by every layer (and sent over the network)."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field, fields
from enum import Enum
from typing import Any


def new_id() -> str:
    return uuid.uuid4().hex[:8]


INSTRUMENT_KINDS = [
    "Power Supply",
    "Multimeter",
    "Signal Generator",
    "Oscilloscope",
    "Spectrum Analyzer",
    "Electronic Load",
    "Other",
]


class ConnectionState(str, Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    ERROR = "error"


class _Serializable:
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)  # type: ignore[call-overload]

    @classmethod
    def from_dict(cls, data: dict[str, Any]):
        known = {f.name for f in fields(cls)}  # type: ignore[arg-type]
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class InstrumentConfig(_Serializable):
    """How to reach an instrument. ``params`` are transport specific."""

    name: str
    transport: str
    params: dict[str, Any] = field(default_factory=dict)
    kind: str = "Other"
    init_commands: list[str] = field(default_factory=list)
    id: str = field(default_factory=new_id)


@dataclass
class MonitorConfig(_Serializable):
    """A SCPI query sampled periodically and shown in a display."""

    instrument_id: str
    query: str
    name: str = ""
    unit: str = ""
    rate_hz: float = 1.0
    display: str = "digital"
    scale: float = 1.0
    offset: float = 0.0
    field_index: int = 0
    digits: int = 5
    range_min: float | None = None
    range_max: float | None = None
    alarm_low: float | None = None
    alarm_high: float | None = None
    history: int = 10000
    # Trend chart vertical scale, like an oscilloscope: units per division
    # (None = automatic) and the value at the centre of the screen.
    y_per_div: float | None = None
    y_center: float = 0.0
    id: str = field(default_factory=new_id)

    @property
    def title(self) -> str:
        return self.name or self.query
