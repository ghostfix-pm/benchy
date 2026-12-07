"""Transport base class.

A transport moves SCPI text to and from an instrument. To add a new connection
method (VISA, USB-TMC, GPIB, ...), subclass ``Transport``, implement the four
``_open_impl/_close_impl/_send/_recv`` methods, declare the user settings in
``specific_parameters()`` and decorate the class with ``@register_transport``.
The GUI builds the connection form from those parameters automatically.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, ClassVar


class TransportError(Exception):
    """Communication problem (bad settings, timeout, link lost...)."""


class TransportTimeout(TransportError):
    """The instrument did not answer in time."""


class TransportClosed(TransportError):
    """The link was lost or closed by the peer."""


class NotConnectedError(TransportError):
    """Operation requires an open connection."""


def decode_escapes(text: str) -> str:
    return text.replace("\\r", "\r").replace("\\n", "\n").replace("\\t", "\t")


@dataclass
class Param:
    """A user-editable setting of a transport (rendered as a form field)."""

    name: str
    label: str
    kind: str = "str"  # str | int | float | bool
    default: Any = None
    choices: list | None = None
    choices_provider: Callable[[], list] | None = field(default=None, repr=False)
    editable: bool = False  # combo box accepts free text
    minimum: float | None = None
    maximum: float | None = None
    help: str = ""

    def resolved_choices(self) -> list | None:
        if self.choices_provider is not None:
            try:
                return list(self.choices_provider())
            except Exception:  # noqa: BLE001 - a provider must never break the UI
                return list(self.choices or [])
        return self.choices

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "kind": self.kind,
            "default": self.default,
            "choices": self.resolved_choices(),
            "editable": self.editable,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "help": self.help,
        }

    def coerce(self, value: Any) -> Any:
        if value is None:
            return self.default
        try:
            if self.kind == "int":
                return int(float(value))
            if self.kind == "float":
                return float(value)
            if self.kind == "bool":
                if isinstance(value, str):
                    return value.strip().lower() in ("1", "true", "yes", "on")
                return bool(value)
            return str(value)
        except (TypeError, ValueError) as exc:
            raise TransportError(f"Invalid value for '{self.label}': {value!r}") from exc


def common_parameters() -> list[Param]:
    terms = ["\\n", "\\r\\n", "\\r"]
    return [
        Param("timeout", "Timeout (s)", "float", 2.0, minimum=0.05, maximum=120,
              help="Maximum time to wait for an answer."),
        Param("write_termination", "Write termination", "str", "\\n", choices=terms, editable=True),
        Param("read_termination", "Read termination", "str", "\\n", choices=terms, editable=True),
    ]


class Transport(ABC):
    name: ClassVar[str] = ""
    label: ClassVar[str] = ""
    description: ClassVar[str] = ""
    order: ClassVar[int] = 100  # position in the GUI list

    # ---- declaration -------------------------------------------------
    @classmethod
    def specific_parameters(cls) -> list[Param]:
        return []

    @classmethod
    def parameters(cls) -> list[Param]:
        return [*cls.specific_parameters(), *common_parameters()]

    @classmethod
    def describe(cls) -> dict[str, Any]:
        return {
            "name": cls.name,
            "label": cls.label,
            "description": cls.description,
            "params": [p.to_dict() for p in cls.parameters()],
        }

    @classmethod
    def summary(cls, params: dict[str, Any]) -> str:
        """Short human description, e.g. ``COM3 @ 9600``."""
        return ", ".join(str(params.get(p.name, p.default)) for p in cls.specific_parameters())

    # ---- lifecycle ---------------------------------------------------
    def __init__(self, **params: Any) -> None:
        self.params: dict[str, Any] = {}
        for p in self.parameters():
            self.params[p.name] = p.coerce(params.get(p.name, p.default))
        self.timeout = float(self.params["timeout"])
        self.write_termination = decode_escapes(self.params["write_termination"])
        self.read_termination = decode_escapes(self.params["read_termination"]) or "\n"
        self._rx = bytearray()
        self._is_open = False

    @property
    def is_open(self) -> bool:
        return self._is_open

    def open(self) -> None:
        if self._is_open:
            return
        self._rx.clear()
        self._open_impl()
        self._is_open = True

    def close(self) -> None:
        if not self._is_open:
            return
        try:
            self._close_impl()
        finally:
            self._is_open = False

    def __enter__(self) -> "Transport":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---- I/O ----------------------------------------------------------
    def write(self, command: str) -> None:
        self._require_open()
        self._send((command + self.write_termination).encode("latin-1", "replace"))

    def read_line(self, timeout: float | None = None) -> str:
        self._require_open()
        timeout = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + timeout
        term = self.read_termination.encode("latin-1")
        while True:
            idx = self._rx.find(term)
            if idx >= 0:
                line = bytes(self._rx[:idx])
                del self._rx[: idx + len(term)]
                return line.decode("latin-1", "replace").strip()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TransportTimeout(f"No response within {timeout:g} s")
            self._rx += self._recv(min(remaining, 0.05))

    def query(self, command: str, timeout: float | None = None) -> str:
        self._drain()
        self.write(command)
        return self.read_line(timeout)

    def _drain(self) -> None:
        """Discard stale input (e.g. late answers of a timed-out query)."""
        self._rx.clear()
        while self._recv(0):
            pass

    def _require_open(self) -> None:
        if not self._is_open:
            raise NotConnectedError("Transport is not open")

    def estimate_query_time(self, n_bytes: int = 40) -> float:
        """Best-case seconds for one query, used to limit the sample rate."""
        return 0.002

    # ---- to implement --------------------------------------------------
    @abstractmethod
    def _open_impl(self) -> None: ...

    @abstractmethod
    def _close_impl(self) -> None: ...

    @abstractmethod
    def _send(self, data: bytes) -> None: ...

    @abstractmethod
    def _recv(self, timeout: float) -> bytes:
        """Return available bytes, waiting at most ``timeout`` s (0 = don't wait).

        Return ``b""`` when nothing arrived. Raise ``TransportClosed`` when the
        link is gone.
        """
