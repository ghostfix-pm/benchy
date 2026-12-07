"""A small SCPI command parser.

Command specs use the notation of instrument manuals::

    "MEASure[:SCALar]:VOLTage[:DC]?"   upper case = short form, [] = optional
    "CALCulate:MARKer#:Y?"             # = optional numeric suffix (default 1)
"""

from __future__ import annotations

import re
from typing import Callable

Handler = Callable[[list[str], list[int]], object]


class UnknownCommand(Exception):
    pass


def compile_header(spec: str) -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(spec):
        c = spec[i]
        if c.isalpha():
            j = i
            while j < len(spec) and spec[j].isalpha():
                j += 1
            word = spec[i:j]
            k = 0
            while k < len(word) and word[k].isupper():
                k += 1
            short, rest = (word[:k], word[k:]) if k else (word.upper(), "")
            out.append(re.escape(short) + (f"(?:{re.escape(rest.upper())})?" if rest else ""))
            i = j
            continue
        if c == "[":
            out.append("(?:")
        elif c == "]":
            out.append(")?")
        elif c == "#":
            out.append(r"(\d*)")
        else:
            out.append(re.escape(c))
        i += 1
    return re.compile("^:?" + "".join(out) + "$", re.IGNORECASE)


class ScpiParser:
    def __init__(self) -> None:
        self._commands: list[tuple[re.Pattern[str], Handler]] = []

    def add(self, spec: str, handler: Handler) -> None:
        self._commands.append((compile_header(spec), handler))

    def dispatch(self, line: str) -> list[str]:
        responses: list[str] = []
        for part in line.split(";"):
            part = part.strip()
            if not part:
                continue
            header, _, argtext = part.replace("\t", " ").partition(" ")
            args = [a.strip() for a in argtext.split(",")] if argtext.strip() else []
            for pattern, handler in self._commands:
                match = pattern.match(header)
                if match:
                    nums = [int(g) if g else 1 for g in match.groups()]
                    result = handler(args, nums)
                    if result is not None:
                        responses.append(str(result))
                    break
            else:
                raise UnknownCommand(header)
        return responses
