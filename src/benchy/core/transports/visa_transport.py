"""VISA transport (pyvisa): USB-TMC, LAN VXI-11 / HiSLIP / SOCKET, GPIB, serial.

Two VISA libraries can be used:

* ``@py``     pyvisa-py, pure Python, installed with Benchy (USB-TMC needs
              libusb; see the README).
* ``system``  the VISA installed on the computer (NI-VISA, Keysight IO
              Libraries, R&S VISA...). Required for GPIB on most systems.
"""

from __future__ import annotations

import threading
import time
import warnings

from .base import Param, Transport, TransportClosed, TransportError, TransportTimeout
from .registry import register_transport

LIBRARIES = ["@py", "system"]
_PREFIX_ORDER = ("USB", "TCPIP", "GPIB", "VXI", "ASRL")
_LOST_CODES = {"VI_ERROR_CONN_LOST", "VI_ERROR_INV_OBJECT", "VI_ERROR_IO", "VI_ERROR_RSRC_NFOUND",
               "VI_ERROR_NLISTENERS", "VI_ERROR_CLOSING_FAILED"}

_managers: dict[str, object] = {}
_managers_lock = threading.Lock()
_listing_cache: dict[str, tuple[float, list[str]]] = {}
_CACHE_SECONDS = 3.0

# pyvisa-py warns on every reply from instruments that end messages with the
# USB-TMC end flag instead of a newline (e.g. Rigol DS1000E). The reply is fine.
warnings.filterwarnings("ignore", message="read string doesn't end with termination characters")


def _pyvisa():
    try:
        import pyvisa
    except ImportError as exc:
        raise TransportError("VISA support needs pyvisa: pip install pyvisa pyvisa-py pyusb") from exc
    return pyvisa


def resource_manager(library: str):
    """Shared ResourceManager per VISA library (creating one is slow)."""
    pyvisa = _pyvisa()
    key = library or "system"
    with _managers_lock:
        if key not in _managers:
            try:
                _managers[key] = pyvisa.ResourceManager("" if key == "system" else key)
            except (OSError, ValueError) as exc:
                hint = (" Install NI-VISA / Keysight IO Libraries, or choose '@py'." if key == "system"
                        else " Install it with: pip install pyvisa-py pyusb")
                raise TransportError(f"VISA library '{key}' is not available: {exc}.{hint}") from exc
        return _managers[key]


def _sort_key(resource: str) -> tuple[int, str]:
    upper = resource.upper()
    for i, prefix in enumerate(_PREFIX_ORDER):
        if upper.startswith(prefix):
            return i, resource
    return len(_PREFIX_ORDER), resource


def list_resources(library: str = "@py") -> list[str]:
    """Connected VISA instruments (USB first), cached for a few seconds."""
    cached = _listing_cache.get(library)
    if cached and time.monotonic() - cached[0] < _CACHE_SECONDS:
        return cached[1]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # pyvisa-py nags about optional discovery packages
            found = list(resource_manager(library).list_resources("?*::INSTR"))
    except Exception:  # noqa: BLE001 - listing must never break the dialog
        found = []
    found.sort(key=_sort_key)
    _listing_cache[library] = (time.monotonic(), found)
    return found


def _usb_key(resource: str) -> tuple | None:
    """Comparable form of a USB resource: board, vendor, product, serial.

    ``USB0::0x1AB1::0x0588::DS1ED1...::INSTR`` and ``USB::6833::1416::DS1ED1...\\x00::0::INSTR``
    give the same key: ids may be hex or decimal, and some instruments put a
    NUL at the end of their serial number, which nobody can type.
    """
    parts = resource.strip().split("::")
    if len(parts) < 4 or not parts[0].upper().startswith("USB"):
        return None
    board = parts[0][3:] or "0"
    try:
        vendor, product = int(parts[1], 0), int(parts[2], 0)
    except ValueError:
        return None
    serial = parts[3].replace("\x00", "").strip().upper()
    interface = parts[4] if len(parts) > 5 and parts[4].isdigit() else "0"
    return board, vendor, product, serial, interface


def find_listed_resource(resource: str, listed: list[str]) -> str | None:
    """The detected resource that means the same USB instrument as ``resource``."""
    key = _usb_key(resource)
    if key is None:
        return None
    for candidate in listed:
        if candidate != resource and _usb_key(candidate) == key:
            return candidate
    return None


@register_transport
class VisaTransport(Transport):
    name = "visa"
    label = "VISA (USB-TMC, LAN VXI-11/HiSLIP, GPIB)"
    description = ("Any VISA resource, e.g. USB0::0x1AB1::0x04CE::DS1ZA0000001::INSTR, "
                   "TCPIP0::192.168.1.50::INSTR, TCPIP0::192.168.1.50::hislip0::INSTR, GPIB0::12::INSTR.")
    order = 15

    @classmethod
    def specific_parameters(cls) -> list[Param]:
        return [
            Param("resource", "Resource", "str", "", choices_provider=lambda: list_resources("@py"),
                  editable=True, help="Pick a detected instrument or type a VISA resource string."),
            Param("library", "VISA library", "str", "@py", choices=LIBRARIES, editable=True,
                  help="@py = built-in pyvisa-py. system = NI-VISA / Keysight / R&S VISA installed on this computer."),
        ]

    @classmethod
    def summary(cls, params) -> str:
        return str(params.get("resource") or "?")

    # ---- lifecycle -------------------------------------------------------------
    def _open_impl(self) -> None:
        resource = self.params["resource"].strip()
        if not resource:
            raise TransportError("No VISA resource selected")
        library = self.params["library"]
        rm = resource_manager(library)
        pyvisa = _pyvisa()
        try:
            try:
                self._res = rm.open_resource(resource)
            except (pyvisa.errors.VisaIOError, ValueError):  # pyvisa-py: ValueError("No device found.")
                # A typed USB address may differ from the detected one only in
                # spelling (hex ids, hidden NUL in the serial): use the detected one.
                _listing_cache.pop(library, None)
                listed = find_listed_resource(resource, list_resources(library))
                if listed is None:
                    raise
                self._res = rm.open_resource(listed)
        except pyvisa.errors.VisaIOError as exc:
            raise TransportError(f"Cannot open {resource}: {exc.description}") from exc
        except (OSError, ValueError) as exc:  # e.g. USB permission denied
            raise TransportError(f"Cannot open {resource}: {exc}") from exc
        self._res.timeout = int(self.timeout * 1000)
        self._res.write_termination = self.write_termination
        self._res.read_termination = self.read_termination

    def _close_impl(self) -> None:
        try:
            self._res.close()
        except Exception:  # noqa: BLE001
            pass

    # ---- I/O: VISA does message framing itself ------------------------------
    def _call(self, fn, *args):
        self._require_open()
        pyvisa = _pyvisa()
        try:
            return fn(*args)
        except pyvisa.errors.VisaIOError as exc:
            name = getattr(exc, "abbreviation", "") or ""
            if name == "VI_ERROR_TMO":
                self._device_clear()
                raise TransportTimeout(f"No response within {self.timeout:g} s") from exc
            if name in _LOST_CODES:
                raise TransportClosed(f"VISA link lost: {exc.description}") from exc
            raise TransportError(f"VISA error: {exc.description}") from exc

    def _device_clear(self) -> None:
        """Flush a late answer after a timeout so it is not read by the next query."""
        try:
            self._res.clear()
        except Exception:  # noqa: BLE001 - not supported by every interface (e.g. SOCKET)
            pass

    def write(self, command: str) -> None:
        self._call(self._res.write, command)

    def read_line(self, timeout: float | None = None) -> str:
        if timeout is not None and timeout != self.timeout:
            self._res.timeout = int(timeout * 1000)
            try:
                return self._call(self._res.read).strip()
            finally:
                self._res.timeout = int(self.timeout * 1000)
        return self._call(self._res.read).strip()

    def query(self, command: str, timeout: float | None = None) -> str:
        self.write(command)
        return self.read_line(timeout)

    def _send(self, data: bytes) -> None:
        self._call(self._res.write_raw, data)

    def _recv(self, timeout: float) -> bytes:
        return b""  # unused: reads go through VISA's own framing

    def estimate_query_time(self, n_bytes: int = 40) -> float:
        resource = str(self.params.get("resource", "")).upper()
        if resource.startswith("USB"):
            return 0.002
        if resource.startswith("TCPIP"):
            return 0.003
        if resource.startswith("GPIB"):
            return 0.005
        return 0.02  # ASRL: depends on baud rate
