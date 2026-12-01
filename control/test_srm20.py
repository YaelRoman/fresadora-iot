import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import srm20
from sim import SimMachine, sim_machine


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


class OriginTests(unittest.TestCase):
    def test_set_origin_matches_capture(self):
        sim, machine = sim_machine(position=(21340, 26130, -49820, 0, 0, 0),
                                   origin=(97090, 31130, -49820, 0, 0, 0))
        machine.set_origin(machine.origin_here("xy"))
        self.assertIn((0x3336, bytes.fromhex("5c53000012660000643dffff" + "00" * 12)), sim.sets)
        self.assertEqual(machine.work_origin(), (21340, 26130, -49820, 0, 0, 0))

    def test_origin_here_z_keeps_xy(self):
        sim, machine = sim_machine(position=(5000, 6000, -40000, 0, 0, 0),
                                   origin=(1000, 2000, -100, 0, 0, 0))
        self.assertEqual(machine.origin_here("z"), (1000, 2000, -40000, 0, 0, 0))

    def test_set_origin_readback_mismatch_raises(self):
        sim, machine = sim_machine()
        sim.ignore_origin_write = True
        with self.assertRaises(srm20.SRM20Error):
            machine.set_origin((1000, 1000, -1000, 0, 0, 0))

    def test_set_origin_refused_when_not_idle(self):
        sim, machine = sim_machine(state=0x983)
        with self.assertRaises(srm20.SRM20Error):
            machine.set_origin((1000, 1000, -1000, 0, 0, 0))
        self.assertNotIn(0x3336, [c for c, _ in sim.sets])

    def test_set_origin_outside_limits_refused(self):
        sim, machine = sim_machine()
        with self.assertRaises(srm20.SRM20Error):
            machine.set_origin((0, 0, 500, 0, 0, 0))
        self.assertNotIn(0x3336, [c for c, _ in sim.sets])


AIR_TEST = (Path(__file__).resolve().parent.parent / "jobs" / "air-test.nc").read_bytes()


class SimTests(unittest.TestCase):
    def run_until_idle(self, sim, limit=500):
        seen = []
        for _ in range(limit):
            sim.tick()
            seen.append(sim.state)
            if sim.state == 0x82:
                return seen
        self.fail(f"sim never went idle; last state 0x{sim.state:x}")

    def test_job_runs_to_idle(self):
        sim, _ = sim_machine()
        self.assertEqual(sim.write_job(AIR_TEST), len(AIR_TEST))
        self.assertEqual(sim.state, 0x983)
        seen = self.run_until_idle(sim)
        self.assertIn(0x983, seen)
        self.assertIn(0x83, seen)
        self.assertEqual(sim.position[:3], [0, 0, 10000])  # origin 0 + last move

    def test_spindle_job_shows_spindle_bits(self):
        sim, _ = sim_machine()
        sim.write_job(AIR_TEST.replace(b"G0 X0 Y0", b"M03\r\nG0 X0 Y0").replace(b"M30", b"M05\r\nM30"))
        seen = self.run_until_idle(sim)
        self.assertIn(0x10903, seen)

    def test_full_buffer_returns_zero(self):
        sim, _ = sim_machine()
        big = b"G1 X1 F300\r\n" * 2000
        accepted = sim.write_job(big)
        self.assertEqual(accepted, sim.buffer_limit)
        self.assertEqual(sim.write_job(big[accepted:]), 0)
        sim.tick()
        self.assertGreater(sim.write_job(big[accepted:]), 0)

    def test_cover_pauses_and_refuses_resume(self):
        sim, machine = sim_machine()
        sim.write_job(AIR_TEST)
        sim.tick()
        sim.open_cover()
        self.assertEqual(sim.state, 0x200a3)
        left = len(sim.buffer)
        sim.tick()
        self.assertEqual(len(sim.buffer), left)       # nothing is cut while paused
        with self.assertRaisesRegex(srm20.SRM20Error, "cover is open"):
            machine.resume()
        sim.close_cover()
        self.assertTrue(sim.state & srm20.STATE_PAUSED)  # stays paused until resumed
        machine.resume()
        self.run_until_idle(sim)

    def test_cancel_empties_the_job(self):
        sim, machine = sim_machine()
        sim.write_job(AIR_TEST)
        sim.tick()
        machine.cancel()
        self.assertEqual(sim.state, 0x82)
        self.assertEqual(len(sim.buffer), 0)

    def test_unplug_raises_oserror(self):
        sim, machine = sim_machine()
        sim.unplug()
        with self.assertRaises(OSError):
            machine.status()
        with self.assertRaises(OSError):
            sim.write_job(b"G21\r\n")
        sim.replug()
        self.assertEqual(machine.status().word0, 0x980)
        self.assertEqual(machine.work_origin(), (0, 0, 0, 0, 0, 0))  # zeros while homing
        for _ in range(sim.homing_ticks):
            sim.tick()
        self.assertEqual(machine.status().word0, 0x82)

    def test_realtime_job_takes_about_the_estimate(self):
        sim, _ = sim_machine(realtime=True)
        sim.write_job(AIR_TEST)
        seconds = 0.0
        while sim.state != 0x82 and seconds < 120:
            sim.tick(0.2)
            seconds += 0.2
        self.assertTrue(28 <= seconds <= 45, seconds)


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
