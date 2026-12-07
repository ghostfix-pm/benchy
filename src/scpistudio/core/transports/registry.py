"""Transport registry: built-in transports plus plugins via entry points."""

from __future__ import annotations

import importlib
import logging
from typing import Any

from .base import Transport, TransportError

log = logging.getLogger(__name__)

_REGISTRY: dict[str, type[Transport]] = {}
_loaded = False

_BUILTIN_MODULES = ("serial_transport", "visa_transport", "tcp_transport", "simulated")
PLUGIN_GROUP = "scpistudio.transports"


def register_transport(cls: type[Transport]) -> type[Transport]:
    """Class decorator that makes a transport available everywhere."""
    if not cls.name:
        raise ValueError(f"{cls.__name__} must define a 'name'")
    _REGISTRY[cls.name] = cls
    return cls


def _ensure_loaded() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    for module in _BUILTIN_MODULES:
        try:
            importlib.import_module(f"{__package__}.{module}")
        except ImportError as exc:  # e.g. pyserial not installed
            log.warning("Transport module %s unavailable: %s", module, exc)
    try:
        from importlib.metadata import entry_points

        for ep in entry_points(group=PLUGIN_GROUP):
            try:
                register_transport(ep.load())
            except Exception as exc:  # noqa: BLE001
                log.warning("Could not load transport plugin %s: %s", ep.name, exc)
    except Exception as exc:  # noqa: BLE001
        log.debug("Entry point discovery failed: %s", exc)


def transport_classes() -> list[type[Transport]]:
    _ensure_loaded()
    return sorted(_REGISTRY.values(), key=lambda c: (c.order, c.label))


def get_transport_class(name: str) -> type[Transport]:
    _ensure_loaded()
    try:
        return _REGISTRY[name]
    except KeyError:
        raise TransportError(f"Unknown connection type '{name}'") from None


def create_transport(name: str, params: dict[str, Any]) -> Transport:
    return get_transport_class(name)(**params)
