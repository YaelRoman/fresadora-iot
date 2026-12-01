import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import srm20


class FakeTransport:
    def __init__(self, order="<", magic=0x1234, flags=0x05000050):
        self.order = order
        self.magic = magic
        self.flags = flags
        self.calls = []

    def vendor_get(self, value, length):
        self.calls.append((value, length))
        if value == srm20.VALUE_IDENTIFY:
            return struct.pack("<H", 0x0102) + struct.pack(self.order + "H", self.magic)
        if value == srm20.VALUE_STATUS:
            return struct.pack(self.order + "II", 7, self.flags)
        if value == srm20.VALUE_EXTENDED_STATUS:
            data = struct.pack(self.order + "II6iIH", 7, self.flags, 1, -2, 3, -4, 5, -6, 9, 8)
            return data.ljust(length, b"\0")
        raise AssertionError(value)


class SimMachine:
    """Replays replies like the real SRM-20 did in the VPanel captures."""

    def __init__(self, position=(13500, 152400, 0, 0, 0, 0), stale=b"", state=0x82):
        self.position = list(position)
        self.state = state
        self.reply = stale
        self.sets = []
        self.busy_polls = 0
        self.refuse = False
        self.override = 100
        self.feed_override = 100
        self.short_ext = 0
        self.snapshot = None
        self.ext_position = None  # override to simulate a mismatch

    def vendor_get(self, value, length):
        if value == srm20.VALUE_IDENTIFY:
            return bytes.fromhex("01003412")
        if value == srm20.VALUE_STATUS:
            if self.busy_polls:
                self.busy_polls -= 1
                return struct.pack("<II", self.state, 0x44)
            refused = 0x10 if self.refuse and self.sets else 0
            return struct.pack("<II", self.state, (len(self.reply) << 24) | refused)
        if value == srm20.VALUE_REPLY:
            if length < 3:
                raise OSError(87, "The parameter is incorrect")  # as on the real PC
            return self.reply[:length]
        if value == srm20.VALUE_EXTENDED_STATUS:
            if self.short_ext:
                self.short_ext -= 1
                return struct.pack("<II", self.state, 4)
            pos = self.ext_position or self.position
            fresh = bytearray(struct.pack("<II6iIH", self.state, 0x30000000, *pos, 0, 0).ljust(56, b"\0"))
            fresh[0x26:0x29] = bytes((self.feed_override, 100, self.override))
            fresh = bytes(fresh)
            previous, self.snapshot = self.snapshot, fresh  # lags one read, like the machine
            return previous or fresh
        raise AssertionError(hex(value))

    def vendor_set(self, value, payload=b""):
        self.sets.append((value, payload))
        self.busy_polls = 2
        replies = {
            0x0251: struct.pack("<6i", *self.position),
            0x025B: struct.pack("<12i", 0, 0, -60500, 0, 0, 0, 203200, 152400, 0, 0, 0, 0),
            0x02C3: bytes(4),
            0x3003: struct.pack("<II", 2000, 7000),
            0x3005: bytes((self.override,)),
        }
        if value == 0x3006:
            self.override = payload[0]
        if value == 0x0258:
            self.feed_override = payload[0]
        if value in replies:
            self.reply = replies[value]
        if value == 0x0262:
            self.position = list(struct.unpack("<I6i", payload)[1:])
        if value == 0x0270:
            self.state |= srm20.STATE_PAUSED
        if value == 0x0272:
            self.state |= srm20.STATE_CANCELLED


def sim_machine(**kwargs):
    sim = SimMachine(**kwargs)
    machine = srm20.Machine(sim)
    machine.poll_interval = 0
    machine.identify()
    return sim, machine


class CommandTests(unittest.TestCase):
    def test_set_request_layout_matches_capture(self):
        self.assertEqual(srm20.vendor_set_request(0x3003), bytes.fromhex("01300300"))
        self.assertEqual(srm20.vendor_set_request(0x3006, b"\x28"), bytes.fromhex("0130060028"))

    def test_jog_bytes_match_vpanel_capture(self):
        sim, machine = sim_machine()
        _, target = machine.plan_jog("x", 0.01)
        machine.move_absolute(target)
        self.assertEqual(sim.sets[-1], (0x0262, bytes.fromhex(
            "ffff0000c63400005053020000000000000000000000000000000000")))
        self.assertEqual([c for c, _ in sim.sets][-2:], [0x02C3, 0x0262])

    def test_read_after_vpanel_left_a_reply(self):
        stale = struct.pack("<6i", 97090, 31130, -49820, 0, 0, 0)  # G54 left by VPanel
        sim, machine = sim_machine(stale=stale)
        self.assertEqual(machine.position(), (13500, 152400, 0, 0, 0, 0))
        self.assertEqual(machine.position(), (13500, 152400, 0, 0, 0, 0))

    def test_wrong_reply_length_is_refused(self):
        sim, machine = sim_machine()
        with self.assertRaises(srm20.SRM20Error):
            machine.read(0x0251, 4)

    def test_jog_outside_limits_is_refused(self):
        sim, machine = sim_machine(position=(1000, 0, 0, 0, 0, 0))
        with self.assertRaises(srm20.SRM20Error):
            machine.plan_jog("x", -2)
        with self.assertRaises(srm20.SRM20Error):
            machine.plan_jog("z", 0.5)
        self.assertNotIn(0x0262, [c for c, _ in sim.sets])

    def test_lagging_status_block_after_a_move(self):
        sim, machine = sim_machine()
        _, target = machine.plan_jog("x", 1)
        machine.move_absolute(target)
        _, target = machine.plan_jog("x", -1)  # failed on the machine before the fix
        self.assertEqual(target[0], 13500)

    def test_short_status_block_is_retried(self):
        sim, machine = sim_machine()
        sim.short_ext = 2
        _, target = machine.plan_jog("x", 1)
        self.assertEqual(target[0], 14500)

    def test_always_short_status_block_is_refused(self):
        sim, machine = sim_machine()
        sim.short_ext = 99
        with self.assertRaises(srm20.SRM20Error):
            machine.plan_jog("x", 1)

    def test_position_mismatch_is_refused(self):
        sim, machine = sim_machine()
        sim.ext_position = (50000, 152400, 0, 0, 0, 0)
        with self.assertRaises(srm20.SRM20Error):
            machine.plan_jog("x", 1)

    def test_home_xy_matches_capture(self):
        sim, machine = sim_machine()
        machine.move_to_origin(srm20.ORIGIN_XY)
        self.assertEqual(sim.sets, [(0x3004, bytes(4)), (0x3501, bytes.fromhex("03000300ffff"))])

    def test_view_matches_capture(self):
        sim, machine = sim_machine()
        machine.view()
        self.assertEqual(sim.sets, [(0x3500, b"\xff\xff")])

    def test_spindle(self):
        sim, machine = sim_machine()
        machine.spindle(7000)
        self.assertEqual(sim.sets[-1], (0x3004, bytes.fromhex("581b0000")))
        with self.assertRaises(srm20.SRM20Error):
            machine.spindle(9000)
        machine.spindle(0)
        self.assertEqual(sim.sets[-1], (0x3004, bytes(4)))

    def test_refused_command_raises(self):
        sim, machine = sim_machine(state=0x200a3)  # job paused by an open cover
        sim.refuse = True
        with self.assertRaisesRegex(srm20.SRM20Error, "cover is open"):
            machine.resume()

    def test_states_from_captures(self):
        self.assertTrue(srm20.Status(0x82, 0).idle)
        self.assertTrue(srm20.Status(0x10182, 0).idle)       # spindle on, idle
        self.assertFalse(srm20.Status(0x980, 0).idle)        # homing after power-on
        self.assertIn("HOMING", srm20.Status(0x980, 0).describe())
        self.assertFalse(srm20.Status(0x983, 0).idle)        # job running
        self.assertFalse(srm20.Status(0x200a3, 0).idle)      # job paused, cover open
        self.assertIn("COVER-OPEN", srm20.Status(0x20082, 0).describe())

    def test_jog_refused_while_homing(self):
        sim, machine = sim_machine(state=0x980)
        with mock.patch.object(srm20, "open_machine") as opened:
            opened.return_value.__enter__.return_value = (machine, machine.status())
            self.assertEqual(srm20.main(["jog", "x", "1", "--yes"]), 2)
        self.assertEqual(sim.sets, [])

    def test_resume_refused_with_cover_open(self):
        sim, machine = sim_machine(state=0x200a3)
        with mock.patch.object(srm20, "open_machine") as opened:
            opened.return_value.__enter__.return_value = (machine, machine.status())
            self.assertEqual(srm20.main(["resume", "--yes"]), 2)
        self.assertEqual(sim.sets, [])

    def test_spindle_override_matches_capture(self):
        sim, machine = sim_machine()
        self.assertEqual(machine.spindle_override(60), 60)
        self.assertIn((0x3006, b"\x3c"), sim.sets)  # 07c: payload 3c = 60 %
        with self.assertRaises(srm20.SRM20Error):
            machine.spindle_override(150)
        with self.assertRaises(srm20.SRM20Error):
            machine.spindle_override(0)

    def test_feed_override_matches_capture(self):
        sim, machine = sim_machine()
        self.assertEqual(machine.feed_override(), 100)
        self.assertEqual(machine.feed_override(50), 50)
        self.assertIn((0x0258, b"\x32"), sim.sets)  # corrected 07: payload 32 = 50 %
        for bad in (5, 210):
            with self.assertRaises(srm20.SRM20Error):
                machine.feed_override(bad)

    def test_cancel_sequence(self):
        sim, machine = sim_machine(state=0x10903)
        machine.cancel()
        self.assertEqual([c for c, _ in sim.sets], [0x0270, 0x0272, 0x0271])

    def test_jog_command_refuses_when_not_idle(self):
        sim, machine = sim_machine(state=0x10903)
        with mock.patch.object(srm20, "open_machine") as opened:
            opened.return_value.__enter__.return_value = (machine, machine.status())
            self.assertEqual(srm20.main(["jog", "x", "1", "--yes"]), 2)
        self.assertEqual(sim.sets, [])


class ProtocolTests(unittest.TestCase):
    def test_vendor_get_request_layout(self):
        self.assertEqual(srm20.vendor_get_request(0x0100), bytes((1, 1, 0)))
        self.assertEqual(srm20.vendor_get_request(0x0002), bytes((1, 0, 2)))
        with self.assertRaises(ValueError):
            srm20.vendor_get_request(0x10000)

    def check_machine(self, order, magic):
        machine = srm20.Machine(FakeTransport(order, magic))
        machine.identify()
        self.assertEqual(machine.order, order)
        status = machine.status()
        self.assertEqual(status.word0, 7)
        self.assertTrue(status.error)
        self.assertFalse(status.waiting)
        self.assertTrue(status.command_busy)
        self.assertEqual(status.reply_bytes, 5)
        extended = machine.extended_status()
        self.assertEqual(extended.values, (1, -2, 3, -4, 5, -6))
        self.assertEqual((extended.field_20, extended.field_24), (9, 8))

    def test_little_endian(self):
        self.check_machine("<", 0x1234)

    def test_big_endian(self):
        self.check_machine(">", 0x1234)

    def test_unknown_marker_is_rejected(self):
        with self.assertRaises(srm20.SRM20Error):
            srm20.Machine(FakeTransport(magic=0xBEEF)).identify()

    def test_short_extended_status(self):
        transport = FakeTransport()
        transport.vendor_get = lambda value, length: b"\0" * 8
        self.assertIsNone(srm20.Machine(transport).extended_status())


class SendTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.job = Path(folder.name) / "job.nc"
        self.job.write_text("G21\nG0 Z5\n")

    def run_send(self, *extra):
        return srm20.main(["send", str(self.job), *extra])

    def test_preview_never_touches_machine(self):
        with mock.patch.object(srm20, "read_machine") as read, \
                mock.patch.object(srm20, "spool_file") as spool:
            self.assertEqual(self.run_send(), 0)
        read.assert_not_called()
        spool.assert_not_called()

    def machine_state(self, flags):
        return mock.Mock(), srm20.Status(0x82, flags), None

    def test_wrong_confirmation_cancels(self):
        with mock.patch.object(srm20, "installed_printers", return_value=[srm20.DEFAULT_PRINTER]), \
                mock.patch.object(srm20, "read_machine", return_value=self.machine_state(0)), \
                mock.patch("builtins.input", return_value="yes"), \
                mock.patch.object(srm20, "spool_file") as spool:
            self.assertEqual(self.run_send("--execute"), 1)
        spool.assert_not_called()

    def test_cover_open_blocks_send(self):
        state = (mock.Mock(), srm20.Status(0x20082, 0), None)
        with mock.patch.object(srm20, "installed_printers", return_value=[srm20.DEFAULT_PRINTER]), \
                mock.patch.object(srm20, "read_machine", return_value=state), \
                mock.patch("builtins.input") as prompt, \
                mock.patch.object(srm20, "spool_file") as spool:
            self.assertEqual(self.run_send("--execute"), 2)
        prompt.assert_not_called()
        spool.assert_not_called()

    def test_confirmed_send(self):
        with mock.patch.object(srm20, "installed_printers", return_value=[srm20.DEFAULT_PRINTER]), \
                mock.patch.object(srm20, "read_machine", return_value=self.machine_state(0)), \
                mock.patch("builtins.input", return_value="SEND"), \
                mock.patch.object(srm20, "spool_file", return_value=10) as spool:
            self.assertEqual(self.run_send("--execute"), 0)
        spool.assert_called_once_with(self.job, srm20.DEFAULT_PRINTER)


if __name__ == "__main__":
    unittest.main()
