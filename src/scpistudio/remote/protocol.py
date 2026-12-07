"""Wire protocol: one JSON object per line (JSON-RPC style).

request : {"id": 1, "method": "poll", "params": [...]}
response: {"id": 1, "result": ...}  or  {"id": 1, "error": {"type": "...", "message": "..."}}
"""

from __future__ import annotations

import json
from typing import Any, BinaryIO

DEFAULT_PORT = 7777
PROTOCOL_VERSION = 1


def send(stream: BinaryIO, message: dict[str, Any]) -> None:
    stream.write(json.dumps(message, separators=(",", ":")).encode("utf-8") + b"\n")
    stream.flush()


def receive(stream: BinaryIO) -> dict[str, Any] | None:
    line = stream.readline()
    if not line:
        return None
    return json.loads(line)
