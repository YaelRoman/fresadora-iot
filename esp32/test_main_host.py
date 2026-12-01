"""Host tests for main.py with fake MicroPython modules (machine, network, umqtt).

They cover what cannot be exercised on a bare DevKit: the MPU-6050 path, the
LED/buzzer outputs and the MQTT packet handling. Run from the repo root:

    python3 -m unittest esp32/test_main_host.py
"""
import json
import os
import sys
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Clock:
    ms = 0


def _install_fakes():
    time.ticks_ms = lambda: Clock.ms
    time.ticks_diff = lambda a, b: a - b
    time.sleep_ms = lambda ms: None

    machine = types.ModuleType("machine")

    class Pin:
        IN, OUT, PULL_UP = 0, 1, 2
        levels = {}

        def __init__(self, n, mode=None, pull=None, value=None):
            self.n = n
            if mode == Pin.IN:
                Pin.levels.setdefault(n, 1)
            elif value is not None:
                Pin.levels[n] = value

        def value(self, v=None):
            if v is None:
                return Pin.levels.get(self.n, 0)
            Pin.levels[self.n] = v

    class PWM:
        last = None

        def __init__(self, pin, freq=0, duty_u16=0):
            self.f = freq
            self.d = duty_u16
            PWM.last = self

        def freq(self, f):
            self.f = f

        def duty_u16(self, d):
            self.d = d

    class I2C:
        present = False
        accel = (0, 0, 4096)   # raw counts at +-8 g: 1 g on Z
        writes = []
        regs = {}              # register -> value; 0x6B bit 6 = asleep
        reads = []             # Clock.ms of every accelerometer read
        kwargs = {}

        def __init__(self, *a, **k):
            I2C.kwargs = k

        @staticmethod
        def reset_fake():
            I2C.present = False
            I2C.accel = (0, 0, 4096)
            I2C.writes.clear()
            I2C.reads.clear()
            I2C.regs.clear()
            I2C.regs.update({0x75: 0x68, 0x6B: 0x40})   # power-on: asleep

        def _check(self):
            if not I2C.present:
                raise OSError(19)

        def readfrom_mem(self, addr, reg, n):
            self._check()
            return bytes([I2C.regs.get(reg, 0)]) * n

        def writeto_mem(self, addr, reg, data):
            self._check()
            I2C.writes.append((addr, reg, bytes(data)))
            I2C.regs[reg] = data[0]

        def readfrom_mem_into(self, addr, reg, buf):
            self._check()
            I2C.reads.append(Clock.ms)
            asleep = I2C.regs.get(0x6B, 0) & 0x40   # a sleeping MPU reads all zeros
            for i, v in enumerate(I2C.accel):
                buf[2 * i] = 0 if asleep else (v >> 8) & 0xFF
                buf[2 * i + 1] = 0 if asleep else v & 0xFF

    class Timer:
        ONE_SHOT, PERIODIC = 0, 1
        last = None

        def __init__(self, n=-1):
            self.period = None
            self.callback = None
            Timer.last = self

        def init(self, mode=1, period=0, callback=None):
            self.mode, self.period, self.callback = mode, period, callback

        def deinit(self):
            self.period = self.callback = None

    class WDT:
        feeds = 0

        def __init__(self, timeout=0):
            self.timeout = timeout

        def feed(self):
            WDT.feeds += 1

    machine.Pin, machine.PWM, machine.I2C, machine.WDT = Pin, PWM, I2C, WDT
    machine.Timer = Timer
    machine.reset = lambda: (_ for _ in ()).throw(SystemExit("reset"))

    network = types.ModuleType("network")

    class WLAN:
        PM_NONE = 0
        up = True

        def __init__(self, iface):
            pass

        def active(self, v=None):
            return True

        def config(self, **k):
            pass

        def isconnected(self):
            return WLAN.up

        def connect(self, ssid, psk):
            pass

        def disconnect(self):
            pass

        def ifconfig(self):
            return ("10.0.0.2", "", "", "")

    network.WLAN, network.STA_IF = WLAN, 0
    network.hostname = lambda name: None

    class FakeSock:
        def __init__(self):
            self.rx = bytearray()
            self.tx = bytearray()
            self.closed = False
            self.eof = False

        def settimeout(self, t):
            pass

        def setblocking(self, b):
            pass

        def write(self, data):
            if self.closed:
                raise OSError(9)
            self.tx.extend(data)
            if data[0] == 0x82 and MQTTClient.suback is not None:
                # the broker answers SUBSCRIBE (short packet: pid at bytes 2-3)
                self.rx.extend(bytes([0x90, 0x03, data[2], data[3], MQTTClient.suback]))
            return len(data)

        def read(self, n):
            if self.closed:
                raise OSError(9)
            if not self.rx:
                return b"" if self.eof else None
            out = bytes(self.rx[:n])
            del self.rx[:n]
            return out

        def close(self):
            self.closed = True

    umqtt = types.ModuleType("umqtt")
    simple = types.ModuleType("umqtt.simple")

    class MQTTException(Exception):
        pass

    class MQTTClient:
        refuse = False
        fail_after_open = None   # exception raised by connect() after the socket exists
        suback = 0x01            # SUBACK return code; None = the broker never answers
        socks = []

        def __init__(self, client_id, server, port=0, user=None, password=None, keepalive=0):
            self.client_id, self.server, self.port = client_id, server, port
            self.user, self.pswd, self.keepalive = user, password, keepalive
            self.sock = None
            self.pid = 0
            self.lw = None

        def set_last_will(self, topic, msg, retain=False, qos=0):
            self.lw = (topic, msg, retain, qos)

        def connect(self, clean_session=True, timeout=None):
            if MQTTClient.refuse:
                raise OSError(113)
            self.sock = FakeSock()
            MQTTClient.socks.append(self.sock)
            if MQTTClient.fail_after_open is not None:
                raise MQTTClient.fail_after_open

    simple.MQTTClient, simple.MQTTException = MQTTClient, MQTTException
    umqtt.simple = simple

    secrets = types.ModuleType("secrets")
    secrets.WIFI_SSID, secrets.WIFI_PASS = "red", "clave"
    secrets.MQTT_HOST, secrets.MQTT_PORT = "10.0.0.1", 1883
    secrets.MQTT_USER, secrets.MQTT_PASS = "panel", "x"

    saved = {k: sys.modules.get(k) for k in ("machine", "network", "umqtt", "umqtt.simple", "secrets")}
    sys.modules.update({"machine": machine, "network": network, "umqtt": umqtt,
                        "umqtt.simple": simple, "secrets": secrets})
    if HERE not in sys.path:
        sys.path.append(HERE)
    import importlib.util
    spec = importlib.util.spec_from_file_location("panel_main", os.path.join(HERE, "main.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # Give the stdlib "secrets" back to everyone else.
    if saved["secrets"] is None:
        del sys.modules["secrets"]
    else:
        sys.modules["secrets"] = saved["secrets"]
    return mod, machine, network, simple


main, machine, network, simple = _install_fakes()
pl = main.pl


def packets(buf):
    """Split a byte stream into MQTT packets: [(first_byte, body), ...]."""
    out = []
    i = 0
    while i < len(buf):
        op = buf[i]
        i += 1
        sz = 0
        shift = 0
        while True:
            b = buf[i]
            i += 1
            sz |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        out.append((op, bytes(buf[i:i + sz])))
        i += sz
    return out


def published(sock):
    """[(topic, payload, qos, retain, dup, pid)] sent by the panel on this socket."""
    out = []
    for op, body in packets(sock.tx):
        if op & 0xF0 != 0x30:
            continue
        tlen = (body[0] << 8) | body[1]
        topic = body[2:2 + tlen].decode()
        rest = body[2 + tlen:]
        qos = (op >> 1) & 3
        pid = None
        if qos:
            pid = (rest[0] << 8) | rest[1]
            rest = rest[2:]
        out.append((topic, rest.decode(), qos, op & 1, (op >> 3) & 1, pid))
    return out


def publish_packet(topic, payload, qos=1, pid=7):
    t = topic.encode()
    m = payload.encode() if isinstance(payload, str) else payload
    body = bytes([len(t) >> 8, len(t) & 0xFF]) + t
    if qos:
        body += bytes([pid >> 8, pid & 0xFF])
    body += m
    assert len(body) < 128
    return bytes([0x30 | (qos << 1), len(body)]) + body


class PanelHostTest(unittest.TestCase):
    def setUp(self):
        Clock.ms = 1000
        machine.Pin.levels.clear()
        machine.I2C.reset_fake()
        network.WLAN.up = True
        simple.MQTTClient.refuse = False
        simple.MQTTClient.fail_after_open = None
        simple.MQTTClient.suback = 0x01
        simple.MQTTClient.socks.clear()
        self.p = main.Panel()

    def run_ms(self, ms, step=1):
        for _ in range(0, ms, step):
            Clock.ms += step
            self.p.step()

    def sock(self):
        return simple.MQTTClient.socks[-1]

    def leds(self):
        lv = machine.Pin.levels
        return (lv[main.PIN_GREEN], lv[main.PIN_AMBER], lv[main.PIN_RED])

    def test_connect_announces_online_with_last_will_and_subscribes(self):
        self.run_ms(50)
        self.assertTrue(self.p.mqtt_up)
        self.assertEqual(self.p.c.lw, (pl.T_ESTADO, "desconectado", True, 1))
        self.assertEqual(self.p.c.keepalive, main.KEEPALIVE_S)
        pubs = published(self.sock())
        self.assertEqual(pubs[0][:4], (pl.T_ESTADO, "en_linea", 1, 1))
        subs = [body for op, body in packets(self.sock().tx) if op == 0x82]
        self.assertEqual(len(subs), 1)
        self.assertIn(pl.T_CMD.encode(), subs[0])
        self.assertEqual(subs[0][-1], 1)

    def test_runs_without_sensor_latido_reports_mpu_false_and_no_vibracion(self):
        self.run_ms(3500)
        pubs = published(self.sock())
        latidos = [json.loads(m) for t, m, *_ in pubs if t == pl.T_LATIDO]
        self.assertTrue(3 <= len(latidos) <= 4, latidos)
        self.assertEqual([x["seq"] for x in latidos], list(range(1, len(latidos) + 1)))
        for x in latidos:
            self.assertEqual(x["v"], 1)
            self.assertIs(x["mpu"], False)
            self.assertEqual(set(x), {"v", "seq", "uptime_ms", "mpu"})
        self.assertAlmostEqual(latidos[1]["uptime_ms"] - latidos[0]["uptime_ms"], 1000, delta=2)
        self.assertFalse([1 for t, *_ in pubs if t == pl.T_VIBRACION])
        self.assertGreater(machine.WDT.feeds, 0)

    def test_sensor_plugged_later_is_detected_and_reported(self):
        self.run_ms(1500)
        machine.I2C.present = True
        self.run_ms(main.MPU_RETRY_MS + 2500)
        self.assertTrue(self.p.mpu_ok)
        regs = {reg: data for _, reg, data in machine.I2C.writes}
        self.assertEqual(regs[0x1C], b"\x10")   # +-8 g matches accel_g's 4096 LSB/g
        self.assertIn(0x6B, regs)
        pubs = published(self.sock())
        vib = [json.loads(m) for t, m, *_ in pubs if t == pl.T_VIBRACION]
        self.assertTrue(vib)
        self.assertEqual(set(vib[0]), {"v", "seq", "rms_g", "pico_g"})
        self.assertEqual(vib[-1]["rms_g"], 0.0)   # 1 g at rest
        self.assertTrue(json.loads([m for t, m, *_ in pubs if t == pl.T_LATIDO][-1])["mpu"])
        # ~200 Hz: one sample every 5 ms
        self.run_ms(300)
        self.p.vib.result()
        self.run_ms(500)
        self.assertTrue(95 <= self.p.vib.count <= 101, self.p.vib.count)

    def test_vibration_values_and_sensor_unplugged(self):
        machine.I2C.present = True
        self.run_ms(1500)
        self.assertTrue(self.p.mpu_ok)
        machine.I2C.accel = (0, 0, 3 * 4096)    # 3 g -> 2 g over gravity
        self.run_ms(2000)
        vib = [json.loads(m) for t, m, *_ in published(self.sock()) if t == pl.T_VIBRACION]
        self.assertEqual(vib[-1]["rms_g"], 2.0)
        self.assertEqual(vib[-1]["pico_g"], 2.0)
        machine.I2C.present = False
        n = len(vib)
        self.run_ms(3000)
        self.assertFalse(self.p.mpu_ok)
        self.assertTrue(self.p.mqtt_up)
        pubs = published(self.sock())
        self.assertLessEqual(len([1 for t, *_ in pubs if t == pl.T_VIBRACION]), n + 1)
        self.assertFalse(json.loads([m for t, m, *_ in pubs if t == pl.T_LATIDO][-1])["mpu"])

    def test_cmd_sets_light_buzzer_and_armado_and_is_acknowledged(self):
        self.run_ms(50)
        s = self.sock()
        s.rx.extend(publish_packet(
            pl.T_CMD, '{"v":1,"id":"t1","luz":"ambar","buzzer":"armado","armado_id":"a1"}', pid=0x1234))
        self.run_ms(10)
        self.assertEqual(self.leds(), (0, 1, 0))
        self.assertEqual(self.p.armado_id, "a1")
        self.assertIn((0x40, b"\x12\x34"), packets(s.tx))        # PUBACK
        self.assertEqual((machine.PWM.last.f, machine.PWM.last.d), (2000, 16384))   # 25 % duty
        self.run_ms(120)
        self.assertEqual(machine.PWM.last.d, 0)                    # 100 ms beep is over
        # same id again (QoS 1 redelivery) is ignored
        s.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"t1","luz":"rojo","armado_id":"zz"}'))
        s.rx.extend(publish_packet(pl.T_CMD, 'basura'))
        self.run_ms(10)
        self.assertEqual(self.leds(), (0, 1, 0))
        self.assertEqual(self.p.armado_id, "a1")
        self.assertTrue(self.p.mqtt_up)
        s.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"t2","luz":"rojo","armado_id":null}'))
        self.run_ms(10)
        self.assertEqual(self.leds(), (0, 0, 1))
        self.assertIsNone(self.p.armado_id)

    def press_button(self):
        machine.Pin.levels[main.PIN_BUTTON] = 0
        self.run_ms(60)
        machine.Pin.levels[main.PIN_BUTTON] = 1
        self.run_ms(60)

    def botones(self, sock=None):
        return [(json.loads(m), qos, dup, pid)
                for t, m, qos, _r, dup, pid in published(sock or self.sock()) if t == pl.T_BOTON]

    def test_button_publishes_qos1_with_last_armado_id_until_acked(self):
        self.run_ms(50)
        s = self.sock()
        s.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"c1","luz":"ambar","armado_id":"a1"}'))
        self.run_ms(10)
        self.press_button()
        got = self.botones()
        self.assertEqual(len(got), 1)
        msg, qos, dup, pid = got[0]
        self.assertEqual(msg, {"v": 1, "id": "b-%s-1" % self.p.nonce, "armado_id": "a1"})
        self.assertEqual((qos, dup), (1, 0))
        self.run_ms(1100)                       # no PUBACK: resent once, same id, DUP set
        got = self.botones()
        self.assertEqual(len(got), 2)
        self.assertEqual(got[1][0], msg)
        self.assertEqual((got[1][2], got[1][3]), (1, pid))
        s.rx.extend(bytes([0x40, 0x02, pid >> 8, pid & 0xFF]))
        self.run_ms(3000)
        self.assertEqual(len(self.botones()), 2)
        self.assertFalse(self.p.outbox.pending)

    def test_broker_lost_blinks_amber_and_reconnects_without_stale_colour(self):
        self.run_ms(50)
        s1 = self.sock()
        s1.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"c1","luz":"rojo","armado_id":"a1"}'))
        self.run_ms(10)
        self.assertEqual(self.leds(), (0, 0, 1))
        simple.MQTTClient.refuse = True
        s1.eof = True                            # broker closed the connection
        self.run_ms(5)
        self.assertFalse(self.p.mqtt_up)
        seen = set()
        for _ in range(300):
            self.run_ms(10)
            seen.add(self.leds())
        self.assertEqual(seen, {(0, 1, 0), (0, 0, 0)})   # amber blink only, never red
        self.press_button()                       # pressed while the broker is away
        simple.MQTTClient.refuse = False
        for _ in range(1600):                     # backoff is at most 15 s
            self.run_ms(10)
            if self.p.mqtt_up:
                break
        self.assertTrue(self.p.mqtt_up)
        s2 = self.sock()
        self.assertIsNot(s2, s1)
        self.assertEqual(published(s2)[0][:4], (pl.T_ESTADO, "en_linea", 1, 1))
        self.assertNotEqual(self.leds(), (0, 0, 1))      # red is not restored
        self.assertIsNone(self.p.luz)
        self.assertIsNone(self.p.armado_id)              # arming forgotten
        self.assertEqual(self.botones(s2), [])           # ... and the old press dropped

    def test_short_broker_loss_forgets_armado_and_drops_offline_press(self):
        self.run_ms(50)
        s1 = self.sock()
        s1.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"c1","luz":"ambar","armado_id":"a1"}'))
        self.run_ms(10)
        s1.eof = True
        self.run_ms(5)
        self.assertFalse(self.p.mqtt_up)
        self.assertIsNone(self.p.armado_id)       # forgotten at once, however short the loss
        self.press_button()                       # pressed while the broker is away
        self.assertFalse(self.p.outbox.pending)
        self.run_ms(1500)                         # first retry after the 1 s backoff
        self.assertTrue(self.p.mqtt_up)
        self.assertIsNot(self.sock(), s1)
        self.assertIsNone(self.p.armado_id)
        self.assertEqual(self.botones(), [])
        # control answers en_linea with the current arming; a new press uses it
        self.sock().rx.extend(publish_packet(
            pl.T_CMD, '{"v":1,"id":"c2","luz":"ambar","armado_id":"a2"}'))
        self.run_ms(10)
        self.press_button()
        self.assertEqual([m["armado_id"] for m, *_ in self.botones()], ["a2"])

    def test_unacked_press_is_not_resent_on_a_new_connection(self):
        self.run_ms(50)
        s1 = self.sock()
        s1.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"c1","luz":"ambar","armado_id":"a1"}'))
        self.run_ms(10)
        self.press_button()                       # sent on s1, never acknowledged
        self.assertEqual(len(self.botones(s1)), 1)
        s1.eof = True
        self.run_ms(5)
        self.assertFalse(self.p.outbox.pending)
        self.run_ms(1500)
        self.assertTrue(self.p.mqtt_up)
        s2 = self.sock()
        s2.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"c2","luz":"ambar","armado_id":"a1"}'))
        self.run_ms(3000)                         # same armado_id again: still nothing
        self.assertEqual(self.botones(s2), [])

    def test_silent_link_then_reconnect_never_publishes_a_stale_press(self):
        # Review experiment 5: the link goes silent, the operator presses, the
        # loss is only noticed 12 s later.
        self.run_ms(50)
        s1 = self.sock()
        s1.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"c1","luz":"ambar","armado_id":"a1"}'))
        self.run_ms(10)
        self.run_ms(3000, step=5)
        self.press_button()
        for _ in range(4000):
            if not self.p.mqtt_up:
                break
            self.run_ms(5, step=5)
        self.assertFalse(self.p.mqtt_up)
        for _ in range(4000):
            if self.p.mqtt_up:
                break
            self.run_ms(5, step=5)
        s2 = self.sock()
        self.assertIsNot(s2, s1)
        self.run_ms(3000)
        self.assertIsNone(self.p.armado_id)
        self.assertEqual(self.botones(s2), [])
        self.press_button()
        self.assertEqual([m["armado_id"] for m, *_ in self.botones(s2)], [None])

    # ---- connection failures --------------------------------------------------
    def test_malformed_connack_assertion_backs_off_instead_of_crashing(self):
        simple.MQTTClient.fail_after_open = AssertionError()
        self.run_ms(4000)                          # must not raise out of step()
        self.assertFalse(self.p.mqtt_up)
        n = len(simple.MQTTClient.socks)
        self.assertTrue(2 <= n <= 3, n)            # 0 s, +1 s, +2 s: backing off
        self.assertTrue(all(s.closed for s in simple.MQTTClient.socks))
        simple.MQTTClient.fail_after_open = None
        self.run_ms(5000)
        self.assertTrue(self.p.mqtt_up)

    def test_assertion_while_servicing_is_a_lost_connection(self):
        self.run_ms(50)
        s1 = self.sock()

        def boom():
            raise AssertionError("bad packet")
        self.p.c.poll = boom
        self.run_ms(5)
        self.assertFalse(self.p.mqtt_up)
        self.assertTrue(s1.closed)

    def test_rejected_subscription_is_a_failed_connection(self):
        simple.MQTTClient.suback = 0x80
        self.run_ms(7500)
        socks = list(simple.MQTTClient.socks)
        self.assertTrue(3 <= len(socks) <= 4, len(socks))   # 0, +1, +2, +4 s: backing off
        self.assertTrue(all(s.closed for s in socks[:-1]))
        self.assertFalse(self.p.subscribed)
        for s in socks:                             # deaf panel never claims to be alive
            self.assertFalse([1 for t, *_ in published(s) if t == pl.T_LATIDO])
        simple.MQTTClient.suback = 0x01
        self.run_ms(9000)
        self.assertTrue(self.p.mqtt_up and self.p.subscribed)
        self.assertTrue([1 for t, *_ in published(self.sock()) if t == pl.T_LATIDO])

    def test_missing_suback_fails_the_connection_after_3_s(self):
        simple.MQTTClient.suback = None
        self.run_ms(2900)
        s1 = self.sock()
        self.assertTrue(self.p.mqtt_up)
        self.assertFalse(s1.closed)
        self.run_ms(300)
        self.assertTrue(s1.closed)
        self.assertFalse([1 for t, *_ in published(s1) if t == pl.T_LATIDO])
        self.assertEqual(self.leds()[0], 0)
        self.run_ms(9000)                           # 3 s each + growing backoff
        self.assertTrue(2 <= len(simple.MQTTClient.socks) <= 3, len(simple.MQTTClient.socks))

    # ---- MPU-6050 robustness ----------------------------------------------------
    def vibs(self):
        return [json.loads(m) for t, m, *_ in published(self.sock()) if t == pl.T_VIBRACION]

    def latidos(self):
        return [json.loads(m) for t, m, *_ in published(self.sock()) if t == pl.T_LATIDO]

    def test_i2c_runs_at_100_khz(self):
        self.assertEqual(machine.I2C.kwargs.get("freq"), 100000)

    def test_no_samples_for_100_ms_after_configuring_the_sensor(self):
        machine.I2C.present = True
        t0 = Clock.ms
        self.run_ms(400)
        self.assertTrue(self.p.mpu_ok)
        self.assertTrue(machine.I2C.reads)
        self.assertGreaterEqual(machine.I2C.reads[0] - t0, 100)
        self.assertLess(machine.I2C.reads[0] - t0, 130)

    def test_all_zero_samples_are_never_published_as_vibration(self):
        machine.I2C.present = True
        self.run_ms(1500)
        machine.I2C.accel = (0, 0, 0)               # ACKs, returns zeros (review: rms_g 1.0)
        self.run_ms(3000)
        self.assertTrue(all(v["rms_g"] < 0.5 and v["pico_g"] < 0.5 for v in self.vibs()), self.vibs())
        self.assertFalse(self.p.mpu_ok)             # ... and the sensor is reported as failed
        self.assertIs(self.latidos()[-1]["mpu"], False)

    def test_all_ff_samples_are_never_published_as_vibration(self):
        machine.I2C.present = True
        self.run_ms(1500)
        machine.I2C.accel = (0xFFFF, 0xFFFF, 0xFFFF)
        self.run_ms(3000)
        self.assertTrue(all(v["rms_g"] < 0.5 for v in self.vibs()), self.vibs())
        self.assertIs(self.latidos()[-1]["mpu"], False)

    def test_single_bad_sample_is_skipped_without_losing_the_sensor(self):
        machine.I2C.present = True
        self.run_ms(1200)
        machine.I2C.accel = (0, 0, 0)
        self.run_ms(20)
        machine.I2C.accel = (0, 0, 4096)
        self.run_ms(2000)
        self.assertTrue(self.p.mpu_ok)
        self.assertEqual(self.vibs()[-1]["pico_g"], 0.0)

    def test_sensor_back_asleep_after_brownout_is_reprobed_and_reconfigured(self):
        machine.I2C.present = True
        self.run_ms(2500)
        self.assertTrue(self.p.mpu_ok)
        n_cfg = len([1 for _, reg, _d in machine.I2C.writes if reg == 0x1C])
        machine.I2C.regs.update({0x6B: 0x40, 0x1C: 0x00})   # reset: asleep, +-2 g, still ACKs
        self.run_ms(1300)
        self.assertFalse(self.p.mpu_ok)             # noticed within about a second
        self.assertIs(self.latidos()[-1]["mpu"], False)
        self.run_ms(main.MPU_RETRY_MS + 1500)
        self.assertTrue(self.p.mpu_ok)              # woken up and configured again
        self.assertEqual(len([1 for _, reg, _d in machine.I2C.writes if reg == 0x1C]), n_cfg + 1)
        self.assertEqual(machine.I2C.regs[0x1C], 0x10)
        self.assertIs(self.latidos()[-1]["mpu"], True)
        self.assertTrue(all(v["rms_g"] < 0.5 for v in self.vibs()), self.vibs())

    def test_sensor_that_does_not_wake_up_is_not_accepted(self):
        machine.I2C.present = True
        orig = machine.I2C.writeto_mem
        machine.I2C.writeto_mem = lambda self, addr, reg, data: None   # ACKs, ignores writes
        try:
            self.run_ms(3000)
        finally:
            machine.I2C.writeto_mem = orig
        self.assertFalse(self.p.mpu_ok)
        self.assertEqual(self.vibs(), [])

    # ---- buzzer --------------------------------------------------------------------
    def beep(self, name="armado", cid="z1"):
        self.sock().rx.extend(publish_packet(
            pl.T_CMD, '{"v":1,"id":"%s","buzzer":"%s"}' % (cid, name)))
        self.run_ms(5)

    def test_buzzer_is_silent_at_boot(self):
        self.assertEqual(machine.PWM.last.d, 0)
        self.run_ms(50)
        self.assertEqual(machine.PWM.last.d, 0)

    def test_tone_has_a_hard_cap_timer(self):
        self.run_ms(50)
        self.beep("pausa")
        pwm, tm = machine.PWM.last, machine.Timer.last
        self.assertEqual(pwm.d, 16384)
        self.assertEqual(tm.mode, machine.Timer.ONE_SHOT)
        self.assertTrue(400 < tm.period <= 500, tm.period)     # 400 ms tone + small margin
        # the loop is stuck (never reaches the buzzer service); the timer fires
        tm.callback(tm)
        self.assertEqual(pwm.d, 0)
        Clock.ms += 3000
        self.p.step()
        self.assertEqual(pwm.d, 0)
        self.run_ms(500)
        self.assertEqual(pwm.d, 0)

    def test_late_loop_never_restarts_or_extends_a_tone(self):
        self.run_ms(50)
        self.beep("fin")
        self.assertEqual(machine.PWM.last.d, 16384)
        Clock.ms += 3000                              # stall; first pass afterwards silences
        self.p.step()
        self.assertEqual(machine.PWM.last.d, 0)

    def test_connection_loss_silences_the_buzzer(self):
        self.run_ms(50)
        self.beep("pausa")
        self.assertEqual(machine.PWM.last.d, 16384)
        self.sock().eof = True
        self.run_ms(3)
        self.assertFalse(self.p.mqtt_up)
        self.assertEqual(machine.PWM.last.d, 0)
        self.run_ms(300)                              # ... and the rest of the tone is not played
        self.assertEqual(machine.PWM.last.d, 0)

    def test_stop_silences_the_buzzer(self):
        self.run_ms(50)
        self.beep("pausa")
        self.p.stop()
        self.assertEqual(machine.PWM.last.d, 0)

    def test_crash_in_the_loop_leaves_the_buzzer_off(self):
        self.run_ms(50)
        self.beep("pausa")
        pwm = machine.PWM.last
        panel = self.p

        def crash():
            raise ValueError("bug")
        panel.step = crash
        orig = main.Panel
        main.Panel = lambda: panel
        sys.print_exception = lambda e: None           # MicroPython only
        try:
            with self.assertRaises(SystemExit):       # the fake machine.reset()
                main.run()
        finally:
            main.Panel = orig
            del sys.print_exception
        self.assertEqual(pwm.d, 0)

    def test_garbage_is_collected_every_report(self):
        calls = []
        orig = main.gc.collect
        main.gc.collect = lambda: calls.append(Clock.ms)
        try:
            self.run_ms(5200)
        finally:
            main.gc.collect = orig
        self.assertTrue(5 <= len(calls) <= 6, calls)

    def test_debouncer_uses_the_safer_default(self):
        self.assertGreaterEqual(self.p.debouncer.ms, 40)
        self.assertGreaterEqual(self.p.debouncer.min_samples, 5)

    def test_silent_broker_is_detected(self):
        self.run_ms(50)
        s1 = self.sock()
        self.assertTrue([1 for op, _ in packets(s1.tx) if op == 0x82])
        self.run_ms(main.RX_TIMEOUT_MS + 200, step=5)    # never answers anything
        self.assertTrue(s1.closed)
        self.assertTrue([1 for op, _ in packets(s1.tx) if op == 0xC0])   # it did ping

    def test_wifi_down_never_touches_mqtt(self):
        network.WLAN.up = False
        p = main.Panel()
        n = len(simple.MQTTClient.socks)
        for _ in range(2000):
            Clock.ms += 1
            p.step()
        self.assertEqual(len(simple.MQTTClient.socks), n)
        self.assertFalse(p.mqtt_up)


if __name__ == "__main__":
    unittest.main()
