import unittest

import usb.core

import srm20
from usb_linux import PyUsbDevice


class FakeUsb:
    """Stands in for usb.core.Device: records transfers, replays answers."""

    def __init__(self):
        self.controls = []
        self.writes = []
        self.write_error = None
        self.accept = None  # bytes accepted before timing out; None = everything

    def ctrl_transfer(self, request_type, request, value, index, data_or_length, timeout):
        self.controls.append((request_type, request, value, index, data_or_length, timeout))
        if request_type == 0xA1:
            text = b"MFG:Roland;CMD:RML-1;MDL:SRM-20;DES:Roland SRM-20;"
            return bytes((0, len(text) + 2)) + text
        if request_type == 0xC1:
            if value == srm20.VALUE_IDENTIFY:
                return bytearray.fromhex("01003412")
            return bytearray(data_or_length)
        return len(data_or_length)

    def write(self, endpoint, data, timeout):
        if self.write_error:
            raise self.write_error
        if self.accept is not None:
            if self.accept < len(data):
                raise usb.core.USBTimeoutError("timed out")
            self.accept -= len(data)
        self.writes.append((endpoint, bytes(data), timeout))
        return len(data)


class PyUsbDeviceTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeUsb()
        self.device = PyUsbDevice(device=self.fake)

    def test_get_wire_format(self):
        data = self.device.vendor_get(0x0001, 8)
        self.assertEqual(self.fake.controls, [(0xC1, 1, 0x0001, 0, 8, 1000)])
        self.assertIsInstance(data, bytes)
        self.assertEqual(len(data), 8)

    def test_set_wire_format_matches_capture(self):
        self.device.vendor_set(0x3203)
        self.assertEqual(self.fake.controls,
                         [(0x41, 1, 0x3203, 0, bytes.fromhex("01320300"), 1000)])

    def test_set_with_payload(self):
        self.device.vendor_set(0x3006, b"\x28")
        self.assertEqual(self.fake.controls[0][4], bytes.fromhex("0130060028"))

    def test_write_job_returns_partial_on_timeout(self):
        self.fake.write_error = usb.core.USBTimeoutError("timed out")
        self.assertEqual(self.device.write_job(b"G21\r\n"), 0)
        self.fake.write_error = None
        self.assertEqual(self.device.write_job(b"G21\r\n"), 5)
        endpoint, data, timeout = self.fake.writes[0]
        self.assertEqual((endpoint, data), (0x01, b"G21\r\n"))
        self.assertTrue(900 <= timeout <= 1000)

    def test_write_job_counts_whole_packets_before_a_timeout(self):
        data = bytes(range(256)) * 2            # 512 bytes = 8 packets of 64
        self.fake.accept = 200                   # room for 3 packets only
        self.assertEqual(self.device.write_job(data, timeout_ms=50), 192)
        self.assertEqual(b"".join(w[1] for w in self.fake.writes), data[:192])
        self.fake.accept = None
        self.assertEqual(self.device.write_job(data[192:]), 320)
        self.assertEqual(b"".join(w[1] for w in self.fake.writes), data)

    def test_write_job_stops_at_its_deadline_even_if_packets_trickle(self):
        import time
        original = self.fake.write

        def slow(endpoint, data, timeout):
            time.sleep(0.02)                     # the mill frees one packet every 20 ms
            return original(endpoint, data, timeout)
        self.fake.write = slow
        began = time.monotonic()
        sent = self.device.write_job(bytes(4096), timeout_ms=100)
        self.assertLess(time.monotonic() - began, 0.25)
        self.assertTrue(0 < sent < 4096)
        self.assertEqual(sent % 64, 0)
        self.assertEqual(sum(len(w[1]) for w in self.fake.writes), sent)

    def test_other_usb_error_becomes_oserror(self):
        self.fake.write_error = usb.core.USBError("No such device", errno=19)
        with self.assertRaises(OSError):
            self.device.write_job(b"G21\r\n")
        self.fake.ctrl_transfer = lambda *a: (_ for _ in ()).throw(
            usb.core.USBError("Input/output error", errno=5))
        with self.assertRaises(OSError):
            self.device.vendor_get(0x0001, 8)
        with self.assertRaises(OSError):
            self.device.vendor_set(0x0270)

    def test_device_id_skips_length_prefix(self):
        self.assertEqual(self.device.device_id(),
                         "MFG:Roland;CMD:RML-1;MDL:SRM-20;DES:Roland SRM-20;")
        self.assertEqual(self.fake.controls[0][:4], (0xA1, 0, 0, 0))

    def test_machine_identify_through_pyusb(self):
        machine = srm20.Machine(self.device)
        machine.identify()
        self.assertEqual(machine.order, "<")


if __name__ == "__main__":
    unittest.main()
