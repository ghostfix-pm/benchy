"""RS-232 / USB virtual COM port transport (pyserial)."""

from __future__ import annotations

import serial
from serial.tools import list_ports

from .base import Param, Transport, TransportClosed, TransportError
from .registry import register_transport

BAUD_RATES = [1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600]
PARITIES = {"None": serial.PARITY_NONE, "Even": serial.PARITY_EVEN, "Odd": serial.PARITY_ODD,
            "Mark": serial.PARITY_MARK, "Space": serial.PARITY_SPACE}


def available_ports() -> list[str]:
    return [p.device for p in sorted(list_ports.comports(), key=lambda p: p.device)]


@register_transport
class SerialTransport(Transport):
    name = "serial"
    label = "Serial port (RS-232 / USB)"
    description = "COM port on Windows, /dev/tty* on Linux and macOS."
    order = 10

    @classmethod
    def specific_parameters(cls) -> list[Param]:
        ports = available_ports()
        return [
            Param("port", "Port", "str", ports[0] if ports else "", choices_provider=available_ports,
                  editable=True, help="e.g. COM3, /dev/ttyUSB0, /dev/tty.usbserial-1410"),
            Param("baudrate", "Baud rate", "int", 9600, choices=BAUD_RATES, editable=True),
            Param("bytesize", "Data bits", "int", 8, choices=[5, 6, 7, 8]),
            Param("parity", "Parity", "str", "None", choices=list(PARITIES)),
            Param("stopbits", "Stop bits", "float", 1.0, choices=[1.0, 1.5, 2.0]),
            Param("flow", "Flow control", "str", "None", choices=["None", "RTS/CTS", "XON/XOFF", "DSR/DTR"]),
        ]

    @classmethod
    def summary(cls, params) -> str:
        return f"{params.get('port', '?')} @ {params.get('baudrate', 9600)}"

    def _open_impl(self) -> None:
        p = self.params
        if not p["port"]:
            raise TransportError("No serial port selected")
        try:
            self._ser = serial.Serial(
                port=p["port"],
                baudrate=p["baudrate"],
                bytesize=p["bytesize"],
                parity=PARITIES.get(p["parity"], serial.PARITY_NONE),
                stopbits=p["stopbits"],
                timeout=0.02,
                write_timeout=self.timeout,
                rtscts=p["flow"] == "RTS/CTS",
                xonxoff=p["flow"] == "XON/XOFF",
                dsrdtr=p["flow"] == "DSR/DTR",
            )
        except (serial.SerialException, ValueError) as exc:
            raise TransportError(f"Cannot open {p['port']}: {exc}") from exc

    def _close_impl(self) -> None:
        self._ser.close()

    def _send(self, data: bytes) -> None:
        try:
            self._ser.write(data)
            self._ser.flush()
        except (serial.SerialException, OSError) as exc:
            raise TransportClosed(f"Serial write failed: {exc}") from exc

    def _recv(self, timeout: float) -> bytes:
        try:
            waiting = self._ser.in_waiting
            if timeout <= 0:
                return self._ser.read(waiting) if waiting else b""
            return self._ser.read(waiting or 1)  # blocks at most 20 ms
        except (serial.SerialException, OSError) as exc:
            raise TransportClosed(f"Serial read failed: {exc}") from exc

    def estimate_query_time(self, n_bytes: int = 40) -> float:
        p = self.params
        bits = 1 + p["bytesize"] + (0 if p["parity"] == "None" else 1) + p["stopbits"]
        return n_bytes * bits / max(1, p["baudrate"]) + 0.005
