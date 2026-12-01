#!/usr/bin/env python3
"""Minimal Roland SRM-20 tool for Windows. Uses only the Python standard library.

Commands:
  list                 Show USB printer devices and installed printers.
  status               Read machine status. Sends no motion or settings.
  send FILE            Preview a job. Add --execute to really send it.
  jog AXIS MM          Move one axis by MM millimetres (e.g. jog x 1, jog z -0.1).
  view                 VPanel's VIEW button (Z up, table forward).
  home xy|z            Move to the work (user) origin.
  origin xy|z          Set the work origin to the current position.
  spindle on [RPM]|off Start or stop the spindle.
  spindle-override PCT Spindle speed override (VPanel's slider), 16..100 %. Stays set after a job.
  feed-override PCT    Feed (cutting speed) override, 10..200 % in VPanel. Stays set after a job.
  pause | resume | cancel   Control a running job.
  watch                Print every state change until Ctrl+C. Read-only.

The protocol was derived from SRM20ControlAPI.dll and confirmed with USB
captures of VPanel (see PROTOCOL.md). Only commands seen in those captures
are sent. Close VPanel first: the USB device is opened exclusively.
"""
from __future__ import annotations

import argparse
import ctypes
import struct
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol as TypingProtocol

DEFAULT_PRINTER = "Roland SRM-20"
CHUNK_SIZE = 0x8000

VENDOR_REQUEST = 1
VALUE_STATUS = 0x0001
VALUE_IDENTIFY = 0x0002
VALUE_EXTENDED_STATUS = 0x0100
EXTENDED_STATUS_SIZE = 0x38
BYTE_ORDER_MAGIC = 0x1234

FLAG_ERROR = 0x10  # "command refused", e.g. resume while the cover is open
FLAG_WAIT = 0x20
FLAG_COMMAND_BUSY = 0x40

IOCTL_PAR_QUERY_DEVICE_ID = 0x0016000C
IOCTL_USBPRINT_VENDOR_GET_COMMAND = 0x0022003C
IOCTL_USBPRINT_VENDOR_SET_COMMAND = 0x00220038
VALUE_REPLY = 0x0003
MIN_REPLY_BUFFER = 3
MAX_SET_PAYLOAD = 0xFF9

# Commands confirmed in USB captures of VPanel.
CMD_READ_POSITION = 0x0251
CMD_MOVE_ABSOLUTE = 0x0262
CMD_READ_LIMITS = 0x025B
CMD_PRE_JOG = 0x02C3
CMD_PAUSE = 0x0270
CMD_RESUME = 0x0271
CMD_CANCEL = 0x0272
CMD_SPINDLE_RANGE = 0x3003
CMD_SPINDLE_SPEED = 0x3004
CMD_READ_SPINDLE_OVERRIDE = 0x3005
CMD_SPINDLE_OVERRIDE = 0x3006
SPINDLE_OVERRIDE_RANGE = (16, 100)  # the range VPanel's slider produced in captures
CMD_FEED_OVERRIDE = 0x0258
FEED_OVERRIDE_RANGE = (10, 200)     # VPanel slider: 10..200 % in steps of 10
EXT_FEED_OVERRIDE = 0x26            # status block byte offsets
EXT_SPINDLE_OVERRIDE = 0x28
CMD_READ_ORIGIN = 0x3203           # G54 work origin, 6 x i32 (capture 03-set-origin-*)
CMD_SET_ORIGIN = 0x3336
CMD_VIEW = 0x3500
CMD_MOVE_ORIGIN = 0x3501
MOVE_ALL_AXES = 0xFFFF
ORIGIN_XY, ORIGIN_Z = 3, 4

# State word bits seen in captures (meanings inferred from when they appear).
STATE_JOB = 0x01
STATE_READY = 0x02          # clear while the machine homes itself after power-on
STATE_PAUSED = 0x20
STATE_IDLE = 0x80
STATE_SPINDLE = 0x100
STATE_CANCELLING = 0x200
STATE_MOVING = 0x800
STATE_CANCELLED = 0x4000
STATE_SPINDLE_TURNING = 0x10000
STATE_COVER_OPEN = 0x20000
STATE_NAMES = {
    STATE_JOB: "job", STATE_READY: "ready", STATE_PAUSED: "paused", STATE_IDLE: "idle-bit",
    STATE_SPINDLE: "spindle-on", STATE_CANCELLING: "cancelling", 0x400: "moving(0x400)",
    STATE_MOVING: "moving", STATE_CANCELLED: "cancelled", STATE_SPINDLE_TURNING: "spindle-turning",
    STATE_COVER_OPEN: "COVER-OPEN",
}
UNITS_PER_MM = 1000
AXES = "xyz"


class SRM20Error(RuntimeError):
    pass


class Transport(TypingProtocol):
    def vendor_get(self, value: int, length: int) -> bytes: ...
    def vendor_set(self, value: int, payload: bytes) -> None: ...


def vendor_get_request(value: int) -> bytes:
    """Input buffer for IOCTL_USBPRINT_VENDOR_GET_COMMAND."""
    if not 0 <= value <= 0xFFFF:
        raise ValueError("value must fit in 16 bits")
    return bytes((VENDOR_REQUEST, value >> 8, value & 0xFF))


def vendor_set_request(value: int, payload: bytes = b"") -> bytes:
    """Input buffer for IOCTL_USBPRINT_VENDOR_SET_COMMAND."""
    if len(payload) > MAX_SET_PAYLOAD:
        raise ValueError("payload too long")
    return vendor_get_request(value) + b"\0" + payload


@dataclass(frozen=True)
class Status:
    word0: int
    flags: int

    @property
    def error(self) -> bool:
        return bool(self.flags & FLAG_ERROR)

    @property
    def waiting(self) -> bool:
        return bool(self.flags & FLAG_WAIT)

    @property
    def command_busy(self) -> bool:
        return bool(self.flags & FLAG_COMMAND_BUSY)

    @property
    def reply_bytes(self) -> int:
        return self.flags >> 24

    def has(self, bit: int) -> bool:
        return bool(self.word0 & bit)

    @property
    def idle(self) -> bool:
        """Ready for jog/view/home/send: not homing, no job, not moving or paused."""
        return (self.has(STATE_READY) and self.has(STATE_IDLE)
                and not self.has(STATE_JOB | STATE_MOVING | STATE_PAUSED))

    def describe(self) -> str:
        names = [name for bit, name in STATE_NAMES.items() if self.word0 & bit]
        unknown = self.word0 & ~sum(STATE_NAMES)
        if unknown:
            names.append(f"unknown(0x{unknown:x})")
        if not self.has(STATE_READY) and self.has(STATE_MOVING):
            names.append("HOMING")
        return " ".join(names) or "none"


@dataclass(frozen=True)
class ExtendedStatus:
    status: Status
    values: tuple[int, int, int, int, int, int]
    field_20: int
    field_24: int
    raw: bytes


class Machine:
    def __init__(self, transport: Transport):
        self.transport = transport
        self.order = "<"
        self.identity_word = 0
        self.poll_interval = 0.02

    def identify(self) -> None:
        """Learn the byte order the same way the vendor DLL does."""
        data = self.transport.vendor_get(VALUE_IDENTIFY, 4)
        if len(data) != 4:
            raise SRM20Error(f"identify returned {len(data)} bytes, expected 4")
        self.identity_word, magic = struct.unpack("<HH", data)
        if magic == BYTE_ORDER_MAGIC:
            self.order = "<"
        elif magic == 0x3412:
            self.order = ">"
        else:
            raise SRM20Error(f"unexpected identify marker 0x{magic:04x}")

    def status(self) -> Status:
        data = self.transport.vendor_get(VALUE_STATUS, 8)
        if len(data) != 8:
            raise SRM20Error(f"status returned {len(data)} bytes, expected 8")
        return Status(*struct.unpack(self.order + "II", data))

    def extended_status(self) -> ExtendedStatus | None:
        data = self.transport.vendor_get(VALUE_EXTENDED_STATUS, EXTENDED_STATUS_SIZE)
        if len(data) < EXTENDED_STATUS_SIZE:
            return None
        word0, flags, *values = struct.unpack_from(self.order + "II6i", data)
        field_20 = struct.unpack_from(self.order + "I", data, 0x20)[0]
        field_24 = struct.unpack_from(self.order + "H", data, 0x24)[0]
        return ExtendedStatus(Status(word0, flags), tuple(values), field_20, field_24, data)

    def full_extended_status(self, attempts: int = 10) -> ExtendedStatus:
        """Fresh status block.

        Each 0x0100 read returns the snapshot taken at the previous read (seen in
        the VPanel captures and on the machine), so the first read is discarded.
        It can also come back as only 8 bytes; VPanel just polls again.
        """
        self.transport.vendor_get(VALUE_EXTENDED_STATUS, EXTENDED_STATUS_SIZE)
        time.sleep(self.poll_interval)
        for _ in range(attempts):
            extended = self.extended_status()
            if extended is not None:
                return extended
            time.sleep(self.poll_interval)
        raise SRM20Error(f"status block was short {attempts} times in a row; not moving")

    # --- commands (only ones confirmed in VPanel captures) ---

    def _wait(self, done, timeout: float, what: str) -> Status:
        deadline = time.monotonic() + timeout
        while True:
            status = self.status()
            if done(status):
                return status
            if time.monotonic() > deadline:
                raise SRM20Error(f"timed out waiting for {what} (state=0x{status.word0:x})")
            time.sleep(self.poll_interval)

    def command(self, cmd: int, payload: bytes = b"") -> None:
        self.transport.vendor_set(cmd, payload)
        status = self._wait(lambda s: not s.command_busy, 10, f"command 0x{cmd:04x}")
        if status.error:
            hint = " The cover is open." if status.has(STATE_COVER_OPEN) else ""
            raise SRM20Error(f"machine refused command 0x{cmd:04x} "
                             f"(state: {status.describe()}).{hint}")

    def read(self, cmd: int, length: int) -> bytes:
        # The top status byte is the length of the latest reply. It drops to 0
        # while a command runs (busy flag 0x40) and is set again when done.
        self.command(cmd)
        status = self._wait(lambda s: s.reply_bytes > 0, 3, f"reply to 0x{cmd:04x}")
        if status.reply_bytes != length:
            raise SRM20Error(f"0x{cmd:04x} offered {status.reply_bytes} reply bytes, "
                             f"expected {length}")
        # VPanel asks for at least 3 bytes (1-byte replies are read with a 3-byte
        # buffer); Windows rejects a 1-byte buffer with WinError 87.
        data = self.transport.vendor_get(VALUE_REPLY, max(length, MIN_REPLY_BUFFER))
        if len(data) != length:
            raise SRM20Error(f"0x{cmd:04x} returned {len(data)} bytes, expected {length}")
        return data

    def _ints(self, cmd: int, count: int) -> tuple[int, ...]:
        return struct.unpack(self.order + f"{count}i", self.read(cmd, 4 * count))

    def position(self) -> tuple[int, ...]:
        return self._ints(CMD_READ_POSITION, 6)

    def limits(self) -> tuple[tuple[int, ...], tuple[int, ...]]:
        values = self._ints(CMD_READ_LIMITS, 12)
        return values[:6], values[6:]

    def spindle_range(self) -> tuple[int, int]:
        return struct.unpack(self.order + "II", self.read(CMD_SPINDLE_RANGE, 8))

    def plan_jog(self, axis: str, distance: float) -> tuple[tuple[int, ...], tuple[int, ...]]:
        """Return (current, target) in machine units; refuse targets outside the limits."""
        index = AXES.index(axis)
        current = self.position()
        extended = self.full_extended_status()
        if any(abs(a - b) > 10 for a, b in zip(current, extended.values)):
            raise SRM20Error(f"position read ({mm(current)}) does not match the status "
                             f"block ({mm(extended.values)}); not moving")
        low, high = self.limits()
        target = list(current)
        target[index] += round(distance * UNITS_PER_MM)
        if not low[index] <= target[index] <= high[index]:
            raise SRM20Error(
                f"{axis.upper()} target {target[index] / UNITS_PER_MM:.3f} mm is outside "
                f"{low[index] / UNITS_PER_MM:.3f}..{high[index] / UNITS_PER_MM:.3f} mm")
        return current, tuple(target)

    def move_absolute(self, target: tuple[int, ...]) -> None:
        self.read(CMD_PRE_JOG, 4)  # VPanel reads this before every jog
        self.command(CMD_MOVE_ABSOLUTE, struct.pack(self.order + "I6i", MOVE_ALL_AXES, *target))

    def wait_idle(self, timeout: float = 120) -> Status:
        time.sleep(self.poll_interval * 5)  # let the machine report the move first
        return self._wait(lambda s: s.idle and not s.waiting, timeout, "the machine to stop")

    def view(self) -> None:
        self.command(CMD_VIEW, struct.pack(self.order + "H", MOVE_ALL_AXES))

    def move_to_origin(self, axes: int) -> None:
        self.command(CMD_SPINDLE_SPEED, struct.pack(self.order + "I", 0))
        self.command(CMD_MOVE_ORIGIN, struct.pack(self.order + "HHH", 3, axes, MOVE_ALL_AXES))

    def work_origin(self) -> tuple[int, ...]:
        """G54 work origin in machine units (reads zeros while the mill is homing)."""
        return self._ints(CMD_READ_ORIGIN, 6)

    def origin_here(self, axes: str) -> tuple[int, ...]:
        """New origin = current position on `axes` ("xy" or "z"), old origin elsewhere."""
        if axes not in ("xy", "z"):
            raise ValueError("axes must be 'xy' or 'z'")
        position = self.position()
        origin = list(self.work_origin())
        for index in ((0, 1) if axes == "xy" else (2,)):
            origin[index] = position[index]
        return tuple(origin)

    def set_origin(self, origin: tuple[int, ...]) -> None:
        """Write the G54 work origin and check it by reading it back."""
        if len(origin) != 6:
            raise ValueError("origin needs 6 values")
        status = self.status()
        if not status.idle:
            raise SRM20Error(f"machine is not idle ({status.describe()}); origin not changed")
        low, high = self.limits()
        for index, axis in enumerate(AXES):
            if not low[index] <= origin[index] <= high[index]:
                raise SRM20Error(
                    f"{axis.upper()} origin {origin[index] / UNITS_PER_MM:.3f} mm is outside "
                    f"{low[index] / UNITS_PER_MM:.3f}..{high[index] / UNITS_PER_MM:.3f} mm")
        self.command(CMD_SET_ORIGIN, struct.pack(self.order + "6i", *origin))
        stored = self.work_origin()
        if tuple(stored) != tuple(origin):
            raise SRM20Error(f"origin read back as {mm(stored)}, expected {mm(origin)}")

    def spindle(self, rpm: int) -> None:
        if rpm:
            low, high = self.spindle_range()
            if not low <= rpm <= high:
                raise SRM20Error(f"spindle speed must be {low}..{high} RPM")
        self.command(CMD_SPINDLE_SPEED, struct.pack(self.order + "I", rpm))

    def spindle_override(self, percent: int | None = None) -> int:
        """Set the spindle override when percent is given; return the current value."""
        if percent is not None:
            low, high = SPINDLE_OVERRIDE_RANGE
            if not low <= percent <= high:
                raise SRM20Error(f"spindle override must be {low}..{high} %")
            self.command(CMD_SPINDLE_OVERRIDE, bytes((percent,)))
        return self.read(CMD_READ_SPINDLE_OVERRIDE, 1)[0]

    def feed_override(self, percent: int | None = None) -> int:
        """Set the feed override when percent is given; return the current value.

        No read command was seen in the captures; the value is byte 0x26 of the
        status block (feed shown = programmed F x override).
        """
        if percent is not None:
            low, high = FEED_OVERRIDE_RANGE
            if not low <= percent <= high:
                raise SRM20Error(f"feed override must be {low}..{high} %")
            self.command(CMD_FEED_OVERRIDE, bytes((percent,)))
        return self.full_extended_status().raw[EXT_FEED_OVERRIDE]

    def pause(self) -> None:
        self.command(CMD_PAUSE)

    def resume(self) -> None:
        self.command(CMD_RESUME)

    def cancel(self) -> None:
        """VPanel's sequence: pause, cancel, wait, resume."""
        if not self.status().has(STATE_PAUSED):
            self.pause()
            self._wait(lambda s: s.has(STATE_PAUSED), 30, "pause")
        self.command(CMD_CANCEL)
        self._wait(lambda s: s.has(STATE_CANCELLED) or not s.has(STATE_CANCELLING),
                   30, "cancel")
        self.resume()


# --- Windows access -------------------------------------------------------

def _windows():
    if sys.platform != "win32":
        raise SRM20Error("this command must run with Windows Python")
    from ctypes import wintypes
    return ctypes.WinDLL, wintypes


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16),
                ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


class _InterfaceData(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("guid", _GUID),
                ("flags", ctypes.c_uint32), ("reserved", ctypes.c_size_t)]


def usb_printer_paths() -> list[str]:
    WinDLL, w = _windows()
    api = WinDLL("setupapi", use_last_error=True)
    api.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    api.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, w.LPCWSTR, w.HWND, w.DWORD]
    api.SetupDiEnumDeviceInterfaces.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    api.SetupDiGetDeviceInterfaceDetailW.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.DWORD,
        ctypes.POINTER(w.DWORD), ctypes.c_void_p]
    api.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

    guid = _GUID(0x28D78FAD, 0x5A12, 0x11D1,
                 (ctypes.c_ubyte * 8)(0xAE, 0x5B, 0x00, 0x00, 0xF8, 0x03, 0xA8, 0xC2))
    info = api.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x12)
    if info in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    paths: list[str] = []
    try:
        index = 0
        while True:
            item = _InterfaceData(cbSize=ctypes.sizeof(_InterfaceData))
            if not api.SetupDiEnumDeviceInterfaces(
                    info, None, ctypes.byref(guid), index, ctypes.byref(item)):
                break
            index += 1
            needed = w.DWORD()
            api.SetupDiGetDeviceInterfaceDetailW(
                info, ctypes.byref(item), None, 0, ctypes.byref(needed), None)
            buffer = ctypes.create_string_buffer(needed.value)
            header = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            struct.pack_into("<I", buffer, 0, header)
            if api.SetupDiGetDeviceInterfaceDetailW(
                    info, ctypes.byref(item), buffer, needed, None, None):
                paths.append(ctypes.wstring_at(ctypes.addressof(buffer) + 4))
    finally:
        api.SetupDiDestroyDeviceInfoList(info)
    return paths


class UsbPrintDevice:
    def __init__(self, path: str):
        WinDLL, w = _windows()
        self.w = w
        self.k32 = WinDLL("kernel32", use_last_error=True)
        self.k32.CreateFileW.restype = w.HANDLE
        self.k32.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p,
                                         w.DWORD, w.DWORD, w.HANDLE]
        self.k32.DeviceIoControl.restype = w.BOOL
        self.k32.DeviceIoControl.argtypes = [
            w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD,
            ctypes.POINTER(w.DWORD), ctypes.c_void_p]
        self.k32.CloseHandle.argtypes = [w.HANDLE]
        self.handle = self.k32.CreateFileW(path, 0xC0000000, 0, None, 3, 0x80, None)
        if self.handle == w.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self) -> None:
        if self.handle is not None:
            self.k32.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _ioctl(self, code: int, request: bytes | None, length: int) -> bytes:
        output = ctypes.create_string_buffer(length)
        returned = self.w.DWORD()
        input_buffer = ctypes.create_string_buffer(request, len(request)) if request else None
        if not self.k32.DeviceIoControl(self.handle, code, input_buffer,
                                        len(request) if request else 0, output, length,
                                        ctypes.byref(returned), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return output.raw[:returned.value]

    def device_id(self) -> str:
        data = self._ioctl(IOCTL_PAR_QUERY_DEVICE_ID, None, 1024)
        return data.decode("latin-1").replace("\0", "").strip()

    def vendor_get(self, value: int, length: int) -> bytes:
        return self._ioctl(IOCTL_USBPRINT_VENDOR_GET_COMMAND,
                           vendor_get_request(value), length)

    def vendor_set(self, value: int, payload: bytes = b"") -> None:
        self._ioctl(IOCTL_USBPRINT_VENDOR_SET_COMMAND, vendor_set_request(value, payload), 0)


def find_srm20_path() -> str:
    matches, problems = [], []
    for path in usb_printer_paths():
        try:
            with UsbPrintDevice(path) as device:
                if "SRM-20" in device.device_id().upper():
                    matches.append(path)
        except OSError as error:
            problems.append(f"{path}: {error}")
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise SRM20Error("more than one SRM-20 found:\n  " + "\n  ".join(matches))
    detail = "\n  ".join(problems)
    hint = f"\nCould not open:\n  {detail}\nIs VPanel still open?" if detail else ""
    raise SRM20Error("no SRM-20 found. Is it on and connected by USB?" + hint)


class _DocInfo(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("output", ctypes.c_wchar_p),
                ("datatype", ctypes.c_wchar_p)]


def _spooler():
    WinDLL, w = _windows()
    api = WinDLL("winspool.drv", use_last_error=True)
    api.OpenPrinterW.argtypes = [w.LPWSTR, ctypes.POINTER(w.HANDLE), ctypes.c_void_p]
    api.StartDocPrinterW.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(_DocInfo)]
    api.StartDocPrinterW.restype = w.DWORD
    api.WritePrinter.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    for name in ("StartPagePrinter", "EndPagePrinter", "EndDocPrinter",
                 "AbortPrinter", "ClosePrinter"):
        getattr(api, name).argtypes = [w.HANDLE]
    api.EnumPrintersW.argtypes = [w.DWORD, w.LPWSTR, w.DWORD, ctypes.c_void_p, w.DWORD,
                                  ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD)]
    return api, w


def installed_printers() -> list[str]:
    api, w = _spooler()
    needed, count = w.DWORD(), w.DWORD()
    flags = 0x2 | 0x4  # local and connected printers
    api.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(needed), ctypes.byref(count))
    if not needed.value:
        return []
    buffer = ctypes.create_string_buffer(needed.value)
    if not api.EnumPrintersW(flags, None, 4, buffer, needed, ctypes.byref(needed),
                             ctypes.byref(count)):
        raise ctypes.WinError(ctypes.get_last_error())

    class Info4(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar_p), ("server", ctypes.c_wchar_p),
                    ("attributes", w.DWORD)]
    rows = ctypes.cast(buffer, ctypes.POINTER(Info4))
    return [rows[i].name for i in range(count.value)]


def spool_file(path: Path, printer: str) -> int:
    api, w = _spooler()
    handle = w.HANDLE()
    if not api.OpenPrinterW(printer, ctypes.byref(handle), None):
        raise ctypes.WinError(ctypes.get_last_error())
    sent = 0
    try:
        doc = _DocInfo(path.name, None, "RAW")
        if not api.StartDocPrinterW(handle, 1, ctypes.byref(doc)):
            raise ctypes.WinError(ctypes.get_last_error())
        finished = False
        try:
            if not api.StartPagePrinter(handle):
                raise ctypes.WinError(ctypes.get_last_error())
            with path.open("rb") as source:
                while chunk := source.read(CHUNK_SIZE):
                    view = memoryview(chunk)
                    while view:
                        data = ctypes.create_string_buffer(bytes(view), len(view))
                        written = w.DWORD()
                        if not api.WritePrinter(handle, data, len(view), ctypes.byref(written)):
                            raise ctypes.WinError(ctypes.get_last_error())
                        if not written.value:
                            raise SRM20Error("the print system accepted no data")
                        view = view[written.value:]
                        sent += written.value
            api.EndPagePrinter(handle)
            finished = True
        finally:
            if finished:
                api.EndDocPrinter(handle)
            else:
                api.AbortPrinter(handle)
    finally:
        api.ClosePrinter(handle)
    return sent


# --- Commands -------------------------------------------------------------

def read_machine() -> tuple[Machine, Status, ExtendedStatus | None]:
    with UsbPrintDevice(find_srm20_path()) as device:
        machine = Machine(device)
        machine.identify()
        try:
            extended = machine.full_extended_status()
        except SRM20Error:
            extended = None
        return machine, machine.status(), extended


@contextmanager
def open_machine():
    with UsbPrintDevice(find_srm20_path()) as device:
        machine = Machine(device)
        machine.identify()
        yield machine, machine.status()


def confirm(args, message: str) -> bool:
    print(message)
    if args.yes:
        return True
    if input("Type y to continue: ").strip().lower() != "y":
        print("Cancelled. Nothing was sent.")
        return False
    return True


def mm(values) -> str:
    return " ".join(f"{a.upper()}={v / UNITS_PER_MM:.3f}" for a, v in zip(AXES, values))


def require_idle(status: Status) -> None:
    if not status.has(STATE_READY):
        raise SRM20Error("machine is still homing after power-on; wait until it stops")
    if not status.idle:
        raise SRM20Error(f"machine is not idle ({status.describe()}); "
                         "pause/cancel the job or wait")


def cover_note(status: Status) -> str:
    return "\nNOTE: the cover is OPEN." if status.has(STATE_COVER_OPEN) else ""


def cmd_jog(args) -> int:
    with open_machine() as (machine, status):
        require_idle(status)
        current, target = machine.plan_jog(args.axis, args.mm)
        if not confirm(args, f"Move from {mm(current)} to {mm(target)} mm (machine coordinates)"
                       + cover_note(status)):
            return 1
        machine.move_absolute(target)
        machine.wait_idle()
        print(f"Now at {mm(machine.position())} mm")
    return 0


def cmd_view(args) -> int:
    with open_machine() as (machine, status):
        require_idle(status)
        if not confirm(args, "Raise Z fully, then move the table to the VIEW position."
                       + cover_note(status)):
            return 1
        machine.view()
        machine.wait_idle()
        print(f"Now at {mm(machine.position())} mm")
    return 0


def cmd_home(args) -> int:
    axes = ORIGIN_XY if args.axes == "xy" else ORIGIN_Z
    with open_machine() as (machine, status):
        require_idle(status)
        message = "Stop the spindle and move "
        message += "X/Y to the work origin." if axes == ORIGIN_XY else \
            "Z DOWN to the work origin. Check the tool will not hit the work."
        if not confirm(args, message + cover_note(status)):
            return 1
        machine.move_to_origin(axes)
        machine.wait_idle()
        print(f"Now at {mm(machine.position())} mm")
    return 0


def cmd_origin(args) -> int:
    with open_machine() as (machine, status):
        require_idle(status)
        old = machine.work_origin()
        new = machine.origin_here(args.axes)
        if not confirm(args, f"Set the {args.axes.upper()} work origin here.\n"
                             f"  old origin: {mm(old)} mm\n  new origin: {mm(new)} mm"):
            return 1
        machine.set_origin(new)
        print(f"Work origin is now {mm(machine.work_origin())} mm")
    return 0


def cmd_spindle(args) -> int:
    rpm = 0 if args.state == "off" else args.rpm
    with open_machine() as (machine, status):
        if rpm:
            require_idle(status)
            if not confirm(args, f"Start the spindle at {rpm} RPM. Keep clear of the tool."):
                return 1
        machine.spindle(rpm)
        print("Spindle " + (f"set to {rpm} RPM" if rpm else "stopped"))
    return 0


def cmd_spindle_override(args) -> int:
    with open_machine() as (machine, _):
        if args.percent is None:
            print(f"spindle override: {machine.spindle_override()} %")
        else:
            print(f"spindle override set to {machine.spindle_override(args.percent)} %")
    return 0


def cmd_feed_override(args) -> int:
    with open_machine() as (machine, _):
        if args.percent is None:
            print(f"feed override: {machine.feed_override()} %")
        else:
            print(f"feed override set to {machine.feed_override(args.percent)} %")
    return 0


def cmd_job_control(args) -> int:
    with open_machine() as (machine, status):
        if not status.has(STATE_JOB):
            raise SRM20Error(f"no job is running (state=0x{status.word0:x})")
        if args.command == "pause":
            machine.pause()
        elif args.command == "resume":
            if status.has(STATE_COVER_OPEN):
                raise SRM20Error("the cover is open; close it before resuming")
            if not confirm(args, "Resume the job: the spindle restarts and Z goes back down."):
                return 1
            machine.resume()
        else:
            if not confirm(args, "Cancel the running job. It cannot be resumed."):
                return 1
            machine.cancel()
        print(f"{args.command}: done")
    return 0


def cmd_list(_args) -> int:
    print("USB printer devices:")
    paths = usb_printer_paths()
    if not paths:
        print("  none")
    for path in paths:
        try:
            with UsbPrintDevice(path) as device:
                print(f"  {device.device_id() or '(no device ID)'}\n    {path}")
        except OSError as error:
            print(f"  could not open: {error}\n    {path}")
    print("Installed printers:")
    for name in installed_printers():
        print(f"  {name}")
    return 0


def cmd_status(_args) -> int:
    machine, status, extended = read_machine()
    # (read_machine discards the stale first status block)
    print(f"byte order:    {'little' if machine.order == '<' else 'big'} endian")
    print(f"identity word: 0x{machine.identity_word:04x}")
    print(f"status:        word0=0x{status.word0:08x} flags=0x{status.flags:08x}")
    print(f"  state:            {status.describe()}")
    print(f"  refused bit:      {status.error}")
    print(f"  wait bit:         {status.waiting}")
    print(f"  command-busy bit: {status.command_busy}")
    print(f"  reply bytes:      {status.reply_bytes}")
    if extended is None:
        print("extended status: not returned")
    else:
        x, y, z = (v / 1000 for v in extended.values[:3])
        print(f"machine position: X={x:.3f} Y={y:.3f} Z={z:.3f} mm")
        print(f"spindle reading:  {extended.field_20}")
        print(f"current feed:     {extended.field_24} mm/min")
        print(f"feed override:    {extended.raw[EXT_FEED_OVERRIDE]} %")
        print(f"spindle override: {extended.raw[EXT_SPINDLE_OVERRIDE]} %")
        if (extended.raw[EXT_FEED_OVERRIDE], extended.raw[EXT_SPINDLE_OVERRIDE]) != (100, 100):
            print("  NOTE: overrides are not 100 % and will apply to the next job")
        print(f"raw: {extended.raw.hex()}")
    return 0


def cmd_send(args) -> int:
    path = Path(args.file)
    if not path.is_file():
        raise SRM20Error(f"file not found: {path}")
    size = path.stat().st_size
    if size == 0:
        raise SRM20Error("file is empty")
    print(f"file:    {path} ({size} bytes)")
    print(f"printer: {args.printer}")
    with path.open("rb") as source:
        preview = source.read(300).decode("latin-1").splitlines()[:6]
    print("start of file:")
    for line in preview:
        print(f"  {line[:100]}")
    if not args.execute:
        print("Preview only. Nothing was sent. Add --execute to send it.")
        return 0
    if args.printer not in installed_printers():
        raise SRM20Error(f"printer not installed: {args.printer}")
    _, status, extended = read_machine()
    require_idle(status)
    if status.has(STATE_COVER_OPEN):
        raise SRM20Error("the cover is open; close it first (the job would pause at once)")
    if extended is not None:
        feed, spindle = extended.raw[EXT_FEED_OVERRIDE], extended.raw[EXT_SPINDLE_OVERRIDE]
        if (feed, spindle) != (100, 100):
            print(f"NOTE: feed override {feed} %, spindle override {spindle} % "
                  "(left from an earlier job) will apply to this job.")
    print("WARNING: the machine may move and cut as soon as this is sent.")
    if input("Type SEND to continue: ").strip() != "SEND":
        print("Cancelled. Nothing was sent.")
        return 1
    print(f"Sent {spool_file(path, args.printer)} bytes to the print queue.")
    return 0


def cmd_watch(args) -> int:
    """Poll like VPanel does (about 5 times a second) and print each change."""
    with open_machine() as (machine, _):
        last = None
        try:
            while True:
                extended = machine.full_extended_status()
                state = extended.status.word0
                line = (f"{extended.status.describe():<45} {mm(extended.values)} mm "
                        f"feed={extended.field_24} spindle={extended.field_20} "
                        f"feed-ovr={extended.raw[EXT_FEED_OVERRIDE]}% "
                        f"spindle-ovr={extended.raw[EXT_SPINDLE_OVERRIDE]}%")
                key = (state, extended.values[:3], extended.raw[0x26:0x29])
                if key != last:
                    print(time.strftime("%H:%M:%S ") + line, flush=True)
                    last = key
                time.sleep(args.interval)
        except KeyboardInterrupt:
            return 0
        except OSError as error:
            raise SRM20Error(f"lost the machine (powered off or unplugged?): {error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Roland SRM-20 status and job tool")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list").set_defaults(run=cmd_list)
    commands.add_parser("status").set_defaults(run=cmd_status)
    watch = commands.add_parser("watch", help="print state changes until Ctrl+C (read-only)")
    watch.add_argument("--interval", type=float, default=0.2)
    watch.set_defaults(run=cmd_watch)
    send = commands.add_parser("send")
    send.add_argument("file")
    send.add_argument("--printer", default=DEFAULT_PRINTER)
    send.add_argument("--execute", action="store_true")
    send.set_defaults(run=cmd_send)

    def motion(name, run, help_text):
        parser_ = commands.add_parser(name, help=help_text)
        parser_.add_argument("--yes", action="store_true", help="skip the confirmation")
        parser_.set_defaults(run=run)
        return parser_

    jog = motion("jog", cmd_jog, "move one axis by a distance in mm")
    jog.add_argument("axis", choices=list(AXES))
    jog.add_argument("mm", type=float)
    motion("view", cmd_view, "VIEW position")
    home = motion("home", cmd_home, "move to the work origin")
    home.add_argument("axes", choices=["xy", "z"])
    origin = motion("origin", cmd_origin, "set the work origin to the current position")
    origin.add_argument("axes", choices=["xy", "z"])
    spindle = motion("spindle", cmd_spindle, "start or stop the spindle")
    spindle.add_argument("state", choices=["on", "off"])
    spindle.add_argument("rpm", type=int, nargs="?", default=7000)
    override = commands.add_parser("spindle-override", help="read or set the spindle override %%")
    override.add_argument("percent", type=int, nargs="?")
    override.set_defaults(run=cmd_spindle_override)
    feed_ovr = commands.add_parser("feed-override", help="read or set the feed override %%")
    feed_ovr.add_argument("percent", type=int, nargs="?")
    feed_ovr.set_defaults(run=cmd_feed_override)
    for name in ("pause", "resume", "cancel"):
        motion(name, cmd_job_control, f"{name} the running job")
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (SRM20Error, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
