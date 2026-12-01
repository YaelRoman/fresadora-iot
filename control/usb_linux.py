"""pyusb transport for the Roland SRM-20 on Linux (the Raspberry Pi).

Wire format checked against capture 03-set-origin-xy (see docs/PROTOCOL.md):
  GET  control IN  bmRequestType 0xC1, bRequest 1, wValue = command
  SET  control OUT bmRequestType 0x41, bRequest 1, wValue = command,
       data = `01 hi lo 00` + payload (the same buffer Windows' usbprint sends)
  Job  raw file bytes on bulk OUT endpoint 0x01
"""
from __future__ import annotations

import time

import usb.core
import usb.util

from srm20 import SRM20Error, vendor_set_request

VENDOR_ID = 0x0B75
PRODUCT_ID = 0x039F
BULK_OUT = 0x01
CONTROL_TIMEOUT_MS = 1000
INTERFACE = 0
DEFAULT_PACKET = 64


class PyUsbDevice:
    def __init__(self, device=None):
        self.claimed = False
        if device is None:
            device = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
            if device is None:
                raise OSError(19, "no SRM-20 found. Is it on and connected by USB?")
            self.device = device
            self._claim()
        else:
            self.device = device
        self.packet_size = self._packet_size()

    def _claim(self) -> None:
        device = self.device
        try:
            try:
                if device.is_kernel_driver_active(INTERFACE):   # usblp grabs printer-class devices
                    device.detach_kernel_driver(INTERFACE)
            except NotImplementedError:
                pass
            try:
                device.get_active_configuration()
            except usb.core.USBError:
                device.set_configuration()
            usb.util.claim_interface(device, INTERFACE)
            self.claimed = True
        except usb.core.USBError as error:
            raise OSError(error.errno or 5, f"cannot open the SRM-20: {error}") from error

    def _packet_size(self) -> int:
        try:
            config = self.device.get_active_configuration()
            for endpoint in config[(INTERFACE, 0)]:
                if endpoint.bEndpointAddress == BULK_OUT:
                    return endpoint.wMaxPacketSize or DEFAULT_PACKET
        except Exception:
            pass
        return DEFAULT_PACKET

    def _control(self, request_type: int, request: int, value: int, data_or_length):
        try:
            return self.device.ctrl_transfer(request_type, request, value, 0,
                                             data_or_length, CONTROL_TIMEOUT_MS)
        except usb.core.USBError as error:
            raise OSError(error.errno or 5, f"USB error: {error}") from error

    def vendor_get(self, value: int, length: int) -> bytes:
        return bytes(self._control(0xC1, 1, value, length))

    def vendor_set(self, value: int, payload: bytes = b"") -> None:
        self._control(0x41, 1, value, vendor_set_request(value, payload))

    def write_job(self, data: bytes, timeout_ms: int = 1000) -> int:
        """Send job bytes; return how many the mill accepted within `timeout_ms`.

        The mill stops taking data while its buffer is full or the job is
        paused, so a timeout is normal and means "try again later". pyusb does
        not report how much of a timed-out transfer went through, so data goes
        out one USB packet at a time: a packet is either taken or not, and the
        count stays exact. `timeout_ms` also bounds the whole call, so a mill
        that drips packets slowly cannot keep the caller away from its status
        polling for long.
        """
        sent = 0
        view = memoryview(data)
        deadline = time.monotonic() + timeout_ms / 1000
        while sent < len(view):
            left_ms = int((deadline - time.monotonic()) * 1000)
            if left_ms <= 0:
                return sent
            piece = view[sent:sent + self.packet_size]
            try:
                written = self.device.write(BULK_OUT, bytes(piece), max(left_ms, 1))
            except usb.core.USBTimeoutError:
                return sent
            except usb.core.USBError as error:
                raise OSError(error.errno or 5, f"USB error: {error}") from error
            sent += written if written is not None else len(piece)
            if written is not None and written < len(piece):
                return sent
        return sent

    def device_id(self) -> str:
        """IEEE-1284 device ID (printer class GET_DEVICE_ID), without the length prefix."""
        data = bytes(self._control(0xA1, 0, 0, 1024))
        return data[2:].decode("latin-1").replace("\0", "").strip()

    def close(self) -> None:
        if self.device is None:
            return
        try:
            if self.claimed:
                usb.util.release_interface(self.device, INTERFACE)
            usb.util.dispose_resources(self.device)
        except Exception:
            pass
        self.device = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def open_srm20() -> PyUsbDevice:
    """Open the mill and check it really is an SRM-20."""
    device = PyUsbDevice()
    try:
        identity = device.device_id()
    except OSError:
        device.close()
        raise
    if "SRM-20" not in identity.upper():
        device.close()
        raise SRM20Error(f"unexpected device: {identity!r}")
    return device
