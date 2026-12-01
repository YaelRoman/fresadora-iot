"""Pure logic of the operator panel. No hardware, no network.

Runs unchanged under CPython (tests, panel_sim.py) and MicroPython (main.py),
so it avoids typing, dataclasses and anything else MicroPython lacks.
All times are milliseconds on a monotonic clock supplied by the caller.
"""
import json
import math

ROOT = "ibero/iot/alumno08/fresadora"
T_ESTADO = ROOT + "/panel/estado"
T_LATIDO = ROOT + "/panel/latido"
T_BOTON = ROOT + "/panel/boton"
T_VIBRACION = ROOT + "/panel/vibracion"
T_CMD = ROOT + "/panel/cmd"

EN_LINEA = "en_linea"
DESCONECTADO = "desconectado"

# Buzzer melodies: name -> [(Hz, ms), ...]
BUZZ = {
    "armado": [(2000, 100)],
    "fin": [(1500, 150), (2000, 150)],
    "pausa": [(800, 400)],
}

# Light values accepted on panel/cmd.
LUCES = ("verde", "ambar", "rojo", "rojo_parpadeo", "apagado")

WINK_ON_MS = 100      # "connected, no state from control yet": green wink ...
WINK_PERIOD_MS = 2000  # ... once every 2 s


class Debouncer:
    """Debounce an active-low button. update() returns True once per press.

    A level is accepted only after min_samples consecutive samples of it that
    also span at least ms. Time alone is not enough: two noisy samples on
    either side of a loop stall (GC, a slow socket) would look like a held
    button, and a false press on an armed job starts a cut. Any sample at the
    other level starts the count again.
    """

    def __init__(self, ms=45, active=0, min_samples=5):
        self.ms = ms
        self.active = active
        self.min_samples = min_samples
        self._stable = None   # debounced level; None until the first sample
        self._last = None     # last raw level
        self._since = 0       # when the current run of equal samples started
        self._count = 0       # samples in that run

    def update(self, level, now_ms):
        level = 1 if level else 0
        if self._stable is None:
            # Whatever the pin reads at boot is the resting state, not a press.
            self._stable = level
            self._last = level
            self._since = now_ms
            self._count = 1
            return False
        if level != self._last:
            self._last = level
            self._since = now_ms
            self._count = 1
            return False
        if level == self._stable:
            return False
        self._count += 1
        if self._count >= self.min_samples and now_ms - self._since >= self.ms:
            self._stable = level
            return level == self.active
        return False


def light_pattern(luz, now_ms, broker_ok):
    """Return (green, amber, red) as 0/1 for the commanded light at now_ms."""
    if not broker_ok:
        # No broker: amber, 1 Hz. Never a stale colour.
        return (0, 1 if now_ms % 1000 < 500 else 0, 0)
    if luz == "verde":
        return (1, 0, 0)
    if luz == "ambar":
        return (0, 1, 0)
    if luz == "rojo":
        return (0, 0, 1)
    if luz == "rojo_parpadeo":
        return (0, 0, 1 if now_ms % 500 < 250 else 0)
    if luz == "apagado":
        return (0, 0, 0)
    # Connected but control has not said anything since (re)connecting.
    return (1 if now_ms % WINK_PERIOD_MS < WINK_ON_MS else 0, 0, 0)


class VibrationWindow:
    """Accumulates acceleration samples (in g); RMS and peak of | |a| - 1 g |."""

    def __init__(self):
        self.count = 0
        self._sum_sq = 0.0
        self._peak = 0.0

    def add(self, ax, ay, az):
        d = math.sqrt(ax * ax + ay * ay + az * az) - 1.0
        if d < 0:
            d = -d
        self._sum_sq += d * d
        if d > self._peak:
            self._peak = d
        self.count += 1

    def result(self):
        """Return (rms_g, peak_g) of the window and start a new one."""
        if self.count:
            out = (math.sqrt(self._sum_sq / self.count), self._peak)
        else:
            out = (0.0, 0.0)
        self.count = 0
        self._sum_sq = 0.0
        self._peak = 0.0
        return out


def accel_raw_plausible(raw):
    """False for 6 accelerometer bytes that are all 0x00 or all 0xFF.

    That is what a sleeping, resetting or half-connected MPU-6050 returns while
    still answering on the bus; as an acceleration it would read as 1 g of
    "vibration" (|0| - 1 g). A real sensor always has noise in the low bits.
    """
    first = raw[0]
    if first != 0x00 and first != 0xFF:
        return True
    for b in raw:
        if b != first:
            return True
    return False


def accel_g(raw, lsb_per_g=4096):
    """Convert 6 raw MPU-6050 bytes (ACCEL_XOUT_H..ACCEL_ZOUT_L) to g."""
    out = []
    for i in (0, 2, 4):
        v = (raw[i] << 8) | raw[i + 1]
        if v & 0x8000:
            v -= 0x10000
        out.append(v / lsb_per_g)
    return (out[0], out[1], out[2])


class BuzzerPlayer:
    """Non-blocking melody sequencer. freq(now) is the tone to sound (0 = silent)."""

    def __init__(self):
        self._notes = None
        self._t0 = 0

    def start(self, name, now_ms):
        notes = BUZZ.get(name) if isinstance(name, str) else None
        if not notes:
            return False
        self._notes = notes
        self._t0 = now_ms
        return True

    def stop(self):
        self._notes = None

    def total_ms(self):
        """Length of the melody being played (0 if none)."""
        if self._notes is None:
            return 0
        return sum(ms for _hz, ms in self._notes)

    def freq(self, now_ms):
        if self._notes is None:
            return 0
        t = now_ms - self._t0
        for hz, ms in self._notes:
            if t < ms:
                return hz
            t -= ms
        self._notes = None
        return 0


def parse_cmd(raw):
    """Parse a panel/cmd payload. Returns a dict {id, luz, buzzer, armado_id} or None.

    Fields with an unexpected type or value come back as None; a payload that is
    not a JSON object with "v": 1 is rejected as a whole.
    """
    try:
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8")
        d = json.loads(raw)
    except Exception:
        return None
    if not isinstance(d, dict) or d.get("v") != 1:
        return None
    cmd_id = d.get("id")
    luz = d.get("luz")
    buzzer = d.get("buzzer")
    armado_id = d.get("armado_id")
    return {
        "id": cmd_id if isinstance(cmd_id, str) else None,
        "luz": luz if luz in LUCES else None,
        "buzzer": buzzer if (isinstance(buzzer, str) and buzzer in BUZZ) else None,
        "armado_id": armado_id if isinstance(armado_id, str) else None,
    }


class RecentIds:
    """Remembers the last few command ids so QoS 1 redeliveries are dropped."""

    def __init__(self, size=16):
        self.size = size
        self._ids = []

    def seen(self, cmd_id):
        """True if cmd_id was already seen; otherwise remember it."""
        if cmd_id is None:
            return False
        if cmd_id in self._ids:
            return True
        self._ids.append(cmd_id)
        if len(self._ids) > self.size:
            self._ids.pop(0)
        return False


class ButtonOutbox:
    """Holds one button press until the broker acknowledges it.

    The press is re-sent with the same id (control drops duplicate ids) on the
    connection it was made on, while the panel's armado_id is still the one
    the press was made under and the press is younger than max_age_ms.
    It never survives a broker loss: connection_lost() drops it, because its
    armado_id was learned before the disconnect and a stale press must never
    start a job. Ids are "b-<nonce>-<seq>"; the nonce is random per boot.
    """

    def __init__(self, nonce, retry_ms=1000, max_age_ms=5000):
        self.nonce = nonce
        self.retry_ms = retry_ms
        self.max_age_ms = max_age_ms
        self.seq = 0
        self.pending = False
        self.retransmit = False
        self.dropped = 0
        self._id = None
        self._armado_id = None
        self._t0 = 0
        self._last_sent = None

    def press(self, armado_id, now_ms):
        self.seq += 1
        self._id = "b-" + str(self.nonce) + "-" + str(self.seq)
        self._armado_id = armado_id
        self._t0 = now_ms
        self._last_sent = None
        self.retransmit = False
        self.pending = True
        return self._id

    def due(self, armado_id, now_ms):
        """Payload to publish now, or None. Drops a press that is no longer valid."""
        if not self.pending:
            return None
        if armado_id != self._armado_id or now_ms - self._t0 > self.max_age_ms:
            self.pending = False
            self.dropped += 1
            return None
        if self._last_sent is not None and now_ms - self._last_sent < self.retry_ms:
            return None
        return {"v": 1, "id": self._id, "armado_id": self._armado_id}

    def sent(self, now_ms):
        self._last_sent = now_ms
        self.retransmit = True

    def acked(self):
        self.pending = False

    def connection_lost(self):
        # The press dies with the connection it was made on.
        if self.pending:
            self.pending = False
            self.dropped += 1
        self._last_sent = None
        self.retransmit = False


class Backoff:
    """Reconnect delay: first_ms, doubling up to max_ms."""

    def __init__(self, first_ms=1000, max_ms=15000):
        self.first_ms = first_ms
        self.max_ms = max_ms
        self._cur = first_ms

    def next(self):
        out = self._cur
        self._cur = min(self._cur * 2, self.max_ms)
        return out

    def reset(self):
        self._cur = self.first_ms


def latido_payload(seq, uptime_ms, mpu):
    return {"v": 1, "seq": seq, "uptime_ms": uptime_ms, "mpu": bool(mpu)}


def vibracion_payload(seq, rms_g, pico_g):
    return {"v": 1, "seq": seq, "rms_g": round(rms_g, 4), "pico_g": round(pico_g, 4)}
