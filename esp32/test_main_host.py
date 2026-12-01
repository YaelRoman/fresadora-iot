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

        def __init__(self, *a, **k):
            pass

        def _check(self):
            if not I2C.present:
                raise OSError(19)

        def readfrom_mem(self, addr, reg, n):
            self._check()
            return b"\x68"

        def writeto_mem(self, addr, reg, data):
            self._check()
            I2C.writes.append((addr, reg, bytes(data)))

        def readfrom_mem_into(self, addr, reg, buf):
            self._check()
            for i, v in enumerate(I2C.accel):
                buf[2 * i] = (v >> 8) & 0xFF
                buf[2 * i + 1] = v & 0xFF

    class WDT:
        feeds = 0

        def __init__(self, timeout=0):
            self.timeout = timeout

        def feed(self):
            WDT.feeds += 1

    machine.Pin, machine.PWM, machine.I2C, machine.WDT = Pin, PWM, I2C, WDT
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
        machine.I2C.present = False
        machine.I2C.accel = (0, 0, 4096)
        machine.I2C.writes.clear()
        network.WLAN.up = True
        simple.MQTTClient.refuse = False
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
        self.assertEqual((machine.PWM.last.f, machine.PWM.last.d), (2000, 32768))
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
        self.assertIsNone(self.p.armado_id)              # offline > 5 s: arming forgotten
        self.assertEqual(self.botones(s2), [])           # ... and the old press dropped

    def test_press_during_short_broker_loss_is_sent_after_reconnect(self):
        self.run_ms(50)
        s1 = self.sock()
        s1.rx.extend(publish_packet(pl.T_CMD, '{"v":1,"id":"c1","luz":"ambar","armado_id":"a1"}'))
        self.run_ms(10)
        s1.eof = True
        self.run_ms(5)
        self.assertFalse(self.p.mqtt_up)
        self.press_button()
        self.run_ms(1500)                         # first retry after the 1 s backoff
        self.assertTrue(self.p.mqtt_up)
        got = self.botones()
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][0]["armado_id"], "a1")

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
