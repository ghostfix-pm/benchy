"""In-process simulated instruments for demo mode and testing."""

from __future__ import annotations

import time

from scpistudio.simulator import SIM_MODELS, create_sim

from .base import Param, Transport
from .registry import register_transport


@register_transport
class SimulatedTransport(Transport):
    name = "sim"
    label = "Simulated instrument (demo)"
    description = "A virtual instrument that answers SCPI like the real thing."
    order = 90

    @classmethod
    def specific_parameters(cls) -> list[Param]:
        return [
            Param("model", "Model", "str", "PSU", choices=list(SIM_MODELS),
                  help=" / ".join(f"{k}: {c.description}" for k, c in SIM_MODELS.items())),
            Param("latency_ms", "Latency (ms)", "float", 2.0, minimum=0, maximum=1000,
                  help="Simulated response time of the link."),
        ]

    @classmethod
    def summary(cls, params) -> str:
        return f"simulated {params.get('model', 'PSU')}"

    def _open_impl(self) -> None:
        self._instrument = create_sim(self.params["model"])
        self._out = bytearray()

    def _close_impl(self) -> None:
        self._out.clear()

    def _send(self, data: bytes) -> None:
        time.sleep(self.params["latency_ms"] / 1000.0)
        text = data.decode("latin-1")
        for line in text.split(self.write_termination or "\n"):
            if line.strip():
                response = self._instrument.handle(line)
                if response is not None:
                    self._out += (response + self.read_termination).encode("latin-1")

    def _recv(self, timeout: float) -> bytes:
        if self._out:
            data = bytes(self._out)
            self._out.clear()
            return data
        if timeout > 0:
            time.sleep(min(timeout, 0.01))
        return b""

    def estimate_query_time(self, n_bytes: int = 40) -> float:
        return self.params["latency_ms"] / 1000.0 + 0.0002
