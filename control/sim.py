"""SRM-20 simulator: replays replies like the real mill did in the VPanel captures.

It implements the same transport interface as the USB devices (`vendor_get`,
`vendor_set`, `write_job`), plus a small job model so services and tests can
run without the machine:

  tick()        advance one poll. Byte mode (default): `consume_rate` bytes of
                the job are "cut" per tick. Realtime mode: `tick(seconds)` moves
                along the tool path at the programmed feed.
  open_cover() / close_cover(), unplug() / replug()   events seen in captures 06 and 08.
"""
from __future__ import annotations

import math
import re
import struct

import srm20

HOME = (0, 152400, 0, 0, 0, 0)          # where the mill ends after homing
RAPID_MM_MIN = 1800.0
_WORD = re.compile(r"([A-Z])\s*([-+]?\d*\.?\d+)")


class SimMachine:
    def __init__(self, position=(13500, 152400, 0, 0, 0, 0), stale=b"", state=0x82,
                 origin=(0, 0, 0, 0, 0, 0), realtime=False):
        self.position = list(position)
        self.origin = list(origin)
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
        self.ignore_origin_write = False
        # job model
        self.realtime = realtime
        self.buffer = bytearray()
        self.buffer_limit = 8192
        self.consume_rate = 64
        self.homing_ticks = 5
        self.job_writes = 0
        self.consumed = 0
        self.feed_now = 0
        self.spindle_reading = 0
        self._partial = b""
        self._ending = 0
        self._homing_left = 0
        self._unplugged = False
        self._refused = False
        self._mode = "G0"
        self._feed = 0.0
        self._move = None       # realtime: [target, mm_per_min] being executed

    # --- transport -----------------------------------------------------------

    def _check_plugged(self):
        if self._unplugged:
            raise OSError(5, "Access is denied")

    def vendor_get(self, value, length):
        self._check_plugged()
        if value == srm20.VALUE_IDENTIFY:
            return bytes.fromhex("01003412")
        if value == srm20.VALUE_STATUS:
            if self.busy_polls:
                self.busy_polls -= 1
                return struct.pack("<II", self.state, 0x44)
            refused = 0x10 if (self.refuse and self.sets) or self._refused else 0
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
            fresh = bytearray(struct.pack(
                "<II6iIH", self.state, 0x30000000, *(int(v) for v in pos),
                int(self.spindle_reading), int(self.feed_now)).ljust(56, b"\0"))
            fresh[0x26:0x29] = bytes((self.feed_override, 100, self.override))
            fresh = bytes(fresh)
            previous, self.snapshot = self.snapshot, fresh  # lags one read, like the machine
            return previous or fresh
        raise AssertionError(hex(value))

    def vendor_set(self, value, payload=b""):
        self._check_plugged()
        self.sets.append((value, payload))
        self.busy_polls = 2
        self._refused = False
        homing = self._homing_left > 0
        replies = {
            0x0251: struct.pack("<6i", *(int(v) for v in self.position)),
            0x025B: struct.pack("<12i", 0, 0, -60500, 0, 0, 0, 203200, 152400, 0, 0, 0, 0),
            0x02C3: bytes(4),
            0x3003: struct.pack("<II", 2000, 7000),
            0x3005: bytes((self.override,)),
            0x3203: struct.pack("<6i", *([0] * 6 if homing else self.origin)),
        }
        if value == 0x3006:
            self.override = payload[0]
        if value == 0x0258:
            self.feed_override = payload[0]
        if value == 0x3336 and not self.ignore_origin_write:
            self.origin = list(struct.unpack("<6i", payload))
        if value in replies:
            self.reply = replies[value]
        if value == 0x0262:
            self.position = list(struct.unpack("<I6i", payload)[1:])
        if value == 0x3501:  # move to work origin: axes 3 = XY, 4 = Z
            axes = struct.unpack("<HHH", payload)[1]
            for index in ((0, 1) if axes == srm20.ORIGIN_XY else (2,)):
                self.position[index] = self.origin[index]
        if value == 0x3500:  # VIEW: Z up, table forward
            self.position[1:3] = [152400, 0]
        if value == 0x0270:
            self.state |= srm20.STATE_PAUSED
            self.state &= ~srm20.STATE_MOVING
        if value == 0x0271:
            if self.state & srm20.STATE_COVER_OPEN and self.state & srm20.STATE_JOB:
                self._refused = True
            elif self.state & srm20.STATE_CANCELLED:
                self._end_job()
            elif self.state & srm20.STATE_JOB:
                self.state &= ~srm20.STATE_PAUSED
                self.state |= 0x900
            else:
                self.state &= ~srm20.STATE_PAUSED
        if value == 0x0272:
            self.state |= srm20.STATE_CANCELLED
            self.buffer.clear()
            self._partial = b""
            self._move = None

    def write_job(self, data: bytes, timeout_ms: int = 1000) -> int:
        """Bulk OUT: returns how many bytes fitted in the machine's buffer."""
        self._check_plugged()
        self.job_writes += 1
        if self._homing_left or self.state & srm20.STATE_CANCELLED:
            return 0
        room = self.buffer_limit - len(self.buffer)
        accepted = bytes(data[:max(room, 0)])
        if accepted:
            self.buffer += accepted
            if not self.state & srm20.STATE_JOB:
                self.state = (self.state & srm20.STATE_COVER_OPEN) | 0x983
                if self.state & srm20.STATE_COVER_OPEN:
                    self.state = (self.state | srm20.STATE_PAUSED) & ~srm20.STATE_MOVING
        return len(accepted)

    def close(self):
        pass

    # --- events ----------------------------------------------------------------

    def open_cover(self):
        self.state |= srm20.STATE_COVER_OPEN
        if self.state & srm20.STATE_JOB:
            self.state |= srm20.STATE_PAUSED
            self.state &= ~(srm20.STATE_MOVING | 0x100)

    def close_cover(self):
        self.state &= ~srm20.STATE_COVER_OPEN

    def unplug(self):
        self._unplugged = True

    def replug(self):
        self._unplugged = False
        self.buffer.clear()
        self._partial = b""
        self._move = None
        self._ending = 0
        self.snapshot = None
        self.feed_now = self.spindle_reading = 0
        self.state = 0x980
        self._homing_left = self.homing_ticks
        self.position = list(HOME)

    # --- job model ---------------------------------------------------------------

    def _end_job(self):
        self.buffer.clear()
        self._partial = b""
        self._move = None
        self._ending = 0
        self.feed_now = self.spindle_reading = 0
        self.state = (self.state & srm20.STATE_COVER_OPEN) | 0x82

    def consume(self, n: int) -> None:
        """Byte mode: the machine "cuts" n bytes of the job."""
        data, self.buffer = self.buffer[:n], self.buffer[n:]
        self.consumed += len(data)
        self._partial += bytes(data)
        while b"\n" in self._partial:
            line, self._partial = self._partial.split(b"\n", 1)
            move = self._execute(line.decode("ascii", "replace"))
            if move:
                self.position[:3] = move[0]
            if self._ending:
                return

    def _execute(self, line: str):
        """Apply one G-code line; return [target, feed] when it is a move."""
        line = re.sub(r"\(.*?\)", "", line).upper()
        target = None
        for letter, number in _WORD.findall(line):
            value = float(number)
            if letter == "G" and int(value) in (0, 1):
                self._mode = "G0" if int(value) == 0 else "G1"
            elif letter == "F":
                self._feed = value
            elif letter in "XYZ":
                index = "XYZ".index(letter)
                target = target or list(self.position[:3])
                target[index] = self.origin[index] + round(value * 1000)
            elif letter == "M" and int(value) == 3:
                self.state = (self.state | 0x10100) & ~srm20.STATE_IDLE
                self.spindle_reading = 8400 * self.override // 100
            elif letter == "M" and int(value) == 5:
                self.state &= ~0x10000
                self.spindle_reading = 0
            elif letter == "M" and int(value) == 30:
                self._ending = 2
                self.buffer.clear()
                self._partial = b""
        if target is None:
            return None
        feed = RAPID_MM_MIN if self._mode == "G0" else self._feed * self.feed_override / 100
        if self._mode == "G1":
            self.feed_now = feed
        return [target, feed or RAPID_MM_MIN]

    def _next_line(self):
        if b"\n" not in self.buffer:
            return None
        end = self.buffer.index(b"\n") + 1
        line, self.buffer = self.buffer[:end], self.buffer[end:]
        self.consumed += len(line)
        return line.decode("ascii", "replace")

    def _advance(self, seconds: float) -> None:
        """Realtime mode: follow the path for `seconds`."""
        while seconds > 0 and not self._ending:
            if self._move is None:
                line = self._next_line()
                if line is None:
                    return
                self._move = self._execute(line)
                continue
            target, feed = self._move
            here = self.position[:3]
            distance = math.dist(here, target) / 1000
            reach = feed / 60 * seconds
            if reach >= distance:
                self.position[:3] = target
                seconds -= distance / (feed / 60) if feed else 0
                self._move = None
            else:
                ratio = reach / distance
                self.position[:3] = [round(a + (b - a) * ratio) for a, b in zip(here, target)]
                seconds = 0

    def tick(self, seconds: float = 0.2) -> None:
        if self._unplugged:
            return
        if self._homing_left:
            self._homing_left -= 1
            if not self._homing_left:
                self.state = 0x82
            return
        if not self.state & srm20.STATE_JOB:
            return
        if self.state & (srm20.STATE_PAUSED | srm20.STATE_COVER_OPEN | srm20.STATE_CANCELLED):
            return
        if self._ending:
            self._ending -= 1
            self.feed_now = self.spindle_reading = 0
            if self._ending:
                self.state = (self.state & srm20.STATE_COVER_OPEN) | 0x83
            else:
                self._end_job()
            return
        if self.realtime:
            self._advance(seconds)
        else:
            self.consume(self.consume_rate)
        if self._ending:
            self.state = (self.state & srm20.STATE_COVER_OPEN) | 0x83
            self._ending = 1


def sim_machine(**kwargs):
    sim = SimMachine(**kwargs)
    machine = srm20.Machine(sim)
    machine.poll_interval = 0
    machine.identify()
    return sim, machine
