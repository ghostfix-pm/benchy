"""Pluggable communication layer (serial, telnet, TCP socket, simulated...)."""

from .base import (
    NotConnectedError,
    Param,
    Transport,
    TransportClosed,
    TransportError,
    TransportTimeout,
)
from .registry import create_transport, get_transport_class, register_transport, transport_classes

__all__ = [
    "NotConnectedError",
    "Param",
    "Transport",
    "TransportClosed",
    "TransportError",
    "TransportTimeout",
    "create_transport",
    "get_transport_class",
    "register_transport",
    "transport_classes",
]
