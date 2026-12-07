"""Convert raw SCPI responses into numbers."""

from __future__ import annotations

import math
import re

_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_BOOLEANS = {"ON": 1.0, "OFF": 0.0, "TRUE": 1.0, "FALSE": 0.0}
# SCPI uses 9.9E37 for "overload / not a number".
_SCPI_OVERLOAD = 9.0e37


def parse_value(response: str, field_index: int = 0) -> float:
    """Return the number in field ``field_index`` of a comma separated response.

    Accepts ``+1.2345E+00``, ``1.2 V``, ``"3.3"``, ``ON``/``OFF``...
    Raises ``ValueError`` when no number can be found.
    """
    fields = [f.strip().strip('"') for f in response.strip().split(",")]
    if field_index >= len(fields):
        raise ValueError(f"Response has {len(fields)} field(s), field {field_index} requested: {response!r}")
    text = fields[field_index]
    if text.upper() in _BOOLEANS:
        return _BOOLEANS[text.upper()]
    match = _NUMBER.search(text)
    if not match:
        raise ValueError(f"No numeric value in response {response!r}")
    value = float(match.group())
    if abs(value) >= _SCPI_OVERLOAD:
        return math.nan
    return value
