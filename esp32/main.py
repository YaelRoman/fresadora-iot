"""Operator panel firmware (ESP32, MicroPython >= 1.22).

Button, three-colour light, buzzer and MPU-6050 vibration sensor, talking MQTT
to the Pi (contract: docs/superpowers/specs, section 5.5). Wiring: README.md.

The loop never blocks for long: Wi-Fi is polled, MQTT sockets have a timeout,
QoS 1 acknowledgements are handled in the loop and a hardware watchdog reboots
the panel if anything hangs. It runs with nothing wired (no MPU-6050, floating
outputs); the sensor is detected again every few seconds.
"""
import binascii
import gc
import json
import os
import sys
import time

import machine
import network
from machine import I2C, PWM, Pin
from umqtt.simple import MQTTClient, MQTTException

import panel_logic as pl

try:
    import secrets
except ImportError:
    secrets = None

# Pins (none of the strapping pins 0, 2, 5, 12, 15)
PIN_BUTTON = 26   # to GND; pull-up (internal + external 4.7-10 k), 100 nF to GND
PIN_GREEN = 16    # 330 ohm to LED
PIN_AMBER = 17
PIN_RED = 18
PIN_BUZZER = 19   # PWM -> 1 k -> NPN base (10 k from the pin to GND)
PIN_SDA = 21
PIN_SCL = 22
MPU_ADDR = 0x68
MPU_PWR = 0x01           # PWR_MGMT_1: awake, PLL clock. Reset value is 0x40 (asleep)
I2C_HZ = 100000          # jumper wires next to motors: slow and robust

SAMPLE_MS = 5            # ~200 Hz accelerometer sampling
REPORT_MS = 1000         # latido and vibracion period
MPU_RETRY_MS = 5000      # look for the sensor again this often
MPU_SETTLE_MS = 100      # no samples for this long after configuring the sensor
MPU_CHECK_MS = 1000      # read PWR_MGMT_1 back this often (sensor reset = asleep)
MPU_BAD_MAX = 20         # this many all-0x00/all-0xFF samples in a row = sensor fault
KEEPALIVE_S = 10         # broker publishes the LWT ~1.5 x this after a hard stop
PING_MS = 4000
RX_TIMEOUT_MS = 12000    # nothing from the broker for this long = connection lost
IO_TIMEOUT_S = 3         # socket timeout for connect / read / write
SUBACK_TIMEOUT_MS = 3000  # no SUBACK this long after connecting = connection failed
WIFI_RETRY_MS = 15000    # restart the Wi-Fi association if it has not come up
OFFLINE_RESET_MS = 600000  # 10 min without broker: reboot as a last resort
WDT_MS = 20000
WDT_DEV_MS = 300000      # after Ctrl-C: time to work on the REPL before the reboot
BUZZ_DUTY = 16384        # 25 %: plenty for a buzzer, half the average current of 50 %
BUZZ_MARGIN_MS = 50      # a tone is cut by a timer this long after its programmed end
BUZZ_TIMER_ID = 1

# Errors that mean "this broker connection is broken" (AssertionError: umqtt
# asserts on a malformed CONNACK). Anything else is a bug and resets the board.
NET_ERRORS = (OSError, MQTTException, IndexError, TypeError, AssertionError)


def log(*args):
    print("[%8d]" % time.ticks_ms(), *args)


class PanelMQTT(MQTTClient):
    """umqtt.simple plus a non-blocking receive path.

    umqtt.simple waits for SUBACK/PUBACK in blocking loops and switches the
    socket back to blocking mode after every check_msg(). Here packets are
    only sent, the answers are picked up by poll(), and the socket always
    keeps a timeout, so a dead link raises OSError instead of hanging.
    """

    def open(self):
        self.connect(True, IO_TIMEOUT_S)
        self.sock.settimeout(IO_TIMEOUT_S)

    def close(self):
        # No DISCONNECT on purpose: the broker then publishes the last will.
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        self.sock = None

    def next_pid(self):
        self.pid = self.pid % 65535 + 1
        return self.pid

    def _wr(self, data):
        n = self.sock.write(data)
        if n is not None and n != len(data):
            raise OSError("mqtt: short write")

    def _rd(self, n):
        if n == 0:
            return b""
        b = self.sock.read(n)
        if b is None or len(b) != n:
            raise OSError("mqtt: short read")
        return b

    @staticmethod
    def _varlen(sz):
        out = bytearray()
        while True:
            b = sz & 0x7F
            sz >>= 7
            if sz:
                out.append(b | 0x80)
            else:
                out.append(b)
                return out

    def send_publish(self, topic, msg, qos=0, retain=False, pid=0, dup=False):
        if isinstance(topic, str):
            topic = topic.encode()
        if isinstance(msg, str):
            msg = msg.encode()
        pkt = bytearray()
        pkt.append(0x30 | (8 if dup else 0) | (qos << 1) | (1 if retain else 0))
        pkt.extend(self._varlen(2 + len(topic) + len(msg) + (2 if qos else 0)))
        pkt.append(len(topic) >> 8)
        pkt.append(len(topic) & 0xFF)
        pkt.extend(topic)
        if qos:
            pkt.append(pid >> 8)
            pkt.append(pid & 0xFF)
        pkt.extend(msg)
        self._wr(pkt)

    def send_subscribe(self, topic, qos=1):
        if isinstance(topic, str):
            topic = topic.encode()
        pid = self.next_pid()
        pkt = bytearray(b"\x82")
        pkt.extend(self._varlen(2 + 2 + len(topic) + 1))
        pkt.append(pid >> 8)
        pkt.append(pid & 0xFF)
        pkt.append(len(topic) >> 8)
        pkt.append(len(topic) & 0xFF)
        pkt.extend(topic)
        pkt.append(qos)
        self._wr(pkt)
        return pid

    def send_ping(self):
        self._wr(b"\xc0\x00")

    def poll(self):
        """Read at most one packet without waiting.

        Returns None (nothing there), ("msg", topic, payload), ("ack", pid),
        ("suback", return_code), ("pong",) or ("other", type).
        """
        s = self.sock
        s.setblocking(False)
        try:
            first = s.read(1)
        finally:
            s.settimeout(IO_TIMEOUT_S)
        if first is None:
            return None
        if first == b"":
            raise OSError("mqtt: closed by broker")
        op = first[0]
        sz = 0
        shift = 0
        while True:
            b = self._rd(1)[0]
            sz |= (b & 0x7F) << shift
            if not b & 0x80:
                break
            shift += 7
            if shift > 21:
                raise OSError("mqtt: bad length")
        kind = op & 0xF0
        if kind == 0x30:  # PUBLISH
            if sz > 2048:
                raise OSError("mqtt: message too long")
            tlen = self._rd(2)
            tlen = (tlen[0] << 8) | tlen[1]
            topic = self._rd(tlen)
            sz -= tlen + 2
            pid = None
            if op & 0x06:
                pid = self._rd(2)
                sz -= 2
            if sz < 0:
                raise OSError("mqtt: bad publish")
            msg = self._rd(sz)
            if op & 0x06 == 0x02:
                self._wr(b"\x40\x02" + pid)
            return ("msg", topic, msg)
        body = self._rd(sz) if sz <= 64 else None
        if body is None:
            raise OSError("mqtt: unexpected packet")
        if kind == 0x40 and sz == 2:  # PUBACK
            return ("ack", (body[0] << 8) | body[1])
        if kind == 0x90 and sz >= 3:  # SUBACK
            return ("suback", body[2])
        if kind == 0xD0:  # PINGRESP
            return ("pong",)
        return ("other", op)


class Panel:
    def __init__(self):
        self.wdt = machine.WDT(timeout=WDT_MS)

        # Outputs first, all off.
        self.led_g = Pin(PIN_GREEN, Pin.OUT, value=0)
        self.led_a = Pin(PIN_AMBER, Pin.OUT, value=0)
        self.led_r = Pin(PIN_RED, Pin.OUT, value=0)
        self._leds = None
        self.pwm = PWM(Pin(PIN_BUZZER), freq=2000, duty_u16=0)
        self.pwm.duty_u16(0)
        self._buzz_hz = 0
        self._buzz_timer = None
        try:
            self._buzz_timer = machine.Timer(BUZZ_TIMER_ID)
        except Exception as e:
            log("sin temporizador para el zumbador:", repr(e))
        self.button = Pin(PIN_BUTTON, Pin.IN, Pin.PULL_UP)

        self._ticks = time.ticks_ms()
        self.now = 0  # uptime in ms; does not wrap like ticks_ms()

        self.debouncer = pl.Debouncer()
        self.buzz = pl.BuzzerPlayer()
        self.vib = pl.VibrationWindow()
        self.recent = pl.RecentIds()
        self.nonce = binascii.hexlify(os.urandom(4)).decode()
        self.outbox = pl.ButtonOutbox(self.nonce)
        self._btn_pid = 0

        self.luz = None
        self.armado_id = None
        self.seq_latido = 0
        self.seq_vib = 0
        self._t_report = 0

        # Vibration sensor: optional.
        self.i2c = None
        self.mpu_ok = False
        self._buf6 = bytearray(6)
        self._t_sample = 0
        self._t_mpu_probe = -MPU_RETRY_MS
        self._t_mpu_ready = 0
        self._t_mpu_check = 0
        self._mpu_bad = 0
        try:
            self.i2c = I2C(0, scl=Pin(PIN_SCL), sda=Pin(PIN_SDA), freq=I2C_HZ)
        except Exception as e:
            log("i2c no disponible:", repr(e))

        # Network
        self.wlan = network.WLAN(network.STA_IF)
        self._t_wifi_try = -WIFI_RETRY_MS
        self._wifi_was_up = False
        self.mqtt_up = False
        self.subscribed = False
        self.backoff = pl.Backoff(first_ms=1000, max_ms=15000)
        self._t_next_mqtt = 0
        self._t_lost = 0
        self._t_connected = 0
        self._t_rx = 0
        self._t_ping = 0
        self.c = None
        if secrets is None:
            log("falta secrets.py: sin red (copie secrets.example.py)")
        else:
            try:
                network.hostname("panel-fresadora")
            except Exception:
                pass
            self.wlan.active(True)
            try:
                self.wlan.config(pm=network.WLAN.PM_NONE)
            except Exception:
                pass
            self.c = PanelMQTT(
                getattr(secrets, "MQTT_CLIENT_ID", "panel-fresadora"),
                secrets.MQTT_HOST,
                port=getattr(secrets, "MQTT_PORT", 1883),
                user=secrets.MQTT_USER,
                password=secrets.MQTT_PASS,
                keepalive=KEEPALIVE_S,
            )
            self.c.set_last_will(pl.T_ESTADO, pl.DESCONECTADO, retain=True, qos=1)
        log("panel listo, nonce", self.nonce)

    # ---- time ----------------------------------------------------------
    def _clock(self):
        t = time.ticks_ms()
        self.now += time.ticks_diff(t, self._ticks)
        self._ticks = t
        return self.now

    # ---- one pass of the main loop ---------------------------------------
    def step(self):
        now = self._clock()
        self.wdt.feed()
        if self.debouncer.update(self.button.value(), now):
            self._pressed(now)
        self._sample(now)
        self._network(now)
        self._outputs(self._clock())

    # ---- button ----------------------------------------------------------
    def _pressed(self, now):
        if not self.mqtt_up:
            # Never queued: it would go out later, on another connection.
            log("boton: sin broker, pulsacion descartada")
            return
        self._btn_pid = self.c.next_pid()
        bid = self.outbox.press(self.armado_id, now)
        log("boton", bid, "armado_id", self.armado_id)

    def simulate_press(self):
        """Test hook: behave exactly as if the debounced button had been pressed."""
        self._pressed(self._clock())

    # ---- vibration sensor --------------------------------------------------
    def _mpu_detect(self, now):
        if self.i2c is None:
            return
        try:
            who = self.i2c.readfrom_mem(MPU_ADDR, 0x75, 1)[0]
            self.i2c.writeto_mem(MPU_ADDR, 0x6B, bytes([MPU_PWR]))  # wake up, PLL clock
            self.i2c.writeto_mem(MPU_ADDR, 0x19, b"\x04")  # 1 kHz / 5 = 200 Hz
            self.i2c.writeto_mem(MPU_ADDR, 0x1A, b"\x02")  # low-pass ~94 Hz
            self.i2c.writeto_mem(MPU_ADDR, 0x1C, b"\x10")  # +-8 g, 4096 LSB/g
            pwr = self.i2c.readfrom_mem(MPU_ADDR, 0x6B, 1)[0]
        except Exception:
            return
        if pwr != MPU_PWR:
            log("mpu-6050 no despierta: PWR_MGMT_1 =", hex(pwr))
            return
        self.vib.result()
        self.mpu_ok = True
        self._mpu_bad = 0
        self._t_mpu_ready = now + MPU_SETTLE_MS  # first samples after wake-up are junk
        self._t_mpu_check = now
        log("mpu-6050 detectado, who_am_i", hex(who))

    def _mpu_fault(self, now, why):
        """Sensor not usable: report mpu false, throw the window away, probe again."""
        self.mpu_ok = False
        self._t_mpu_probe = now
        self.vib.result()
        log("mpu-6050 perdido:", why)

    def _sample(self, now):
        if not self.mpu_ok:
            if now - self._t_mpu_probe >= MPU_RETRY_MS:
                self._t_mpu_probe = now
                self._mpu_detect(now)
            return
        if now < self._t_mpu_ready or now - self._t_sample < SAMPLE_MS:
            return
        self._t_sample = now
        try:
            if now - self._t_mpu_check >= MPU_CHECK_MS:
                # A sensor that browned out is asleep again with its default
                # range, and still answers on the bus.
                self._t_mpu_check = now
                pwr = self.i2c.readfrom_mem(MPU_ADDR, 0x6B, 1)[0]
                if pwr != MPU_PWR:
                    self._mpu_fault(now, "se reinicio (PWR_MGMT_1 = %s)" % hex(pwr))
                    return
            self.i2c.readfrom_mem_into(MPU_ADDR, 0x3B, self._buf6)
        except Exception as e:
            self._mpu_fault(now, repr(e))
            return
        if not pl.accel_raw_plausible(self._buf6):
            # Garbage is skipped, never averaged in as vibration.
            self._mpu_bad += 1
            if self._mpu_bad >= MPU_BAD_MAX:
                self._mpu_fault(now, "lecturas todas 0x00 / 0xFF")
            return
        self._mpu_bad = 0
        ax, ay, az = pl.accel_g(self._buf6)
        self.vib.add(ax, ay, az)

    # ---- network -------------------------------------------------------------
    def _network(self, now):
        if self.c is None:
            return
        if self.mqtt_up:
            try:
                self._service(now)
            except NET_ERRORS as e:
                self._lost(now, e)
            return
        if now - self._t_lost > OFFLINE_RESET_MS:
            log("sin broker demasiado tiempo: reinicio")
            time.sleep_ms(200)
            machine.reset()
        self._connect(now)

    def _connect(self, now):
        if not self.wlan.isconnected():
            if self._wifi_was_up:
                self._wifi_was_up = False
                log("wifi perdido")
            if now - self._t_wifi_try >= WIFI_RETRY_MS:
                self._t_wifi_try = now
                log("wifi: conectando a", secrets.WIFI_SSID)
                try:
                    self.wlan.disconnect()
                except Exception:
                    pass
                try:
                    self.wlan.connect(secrets.WIFI_SSID, secrets.WIFI_PASS)
                except Exception as e:
                    log("wifi:", repr(e))
            return
        if not self._wifi_was_up:
            self._wifi_was_up = True
            self._t_next_mqtt = now
            log("wifi ok", self.wlan.ifconfig()[0])
        if now < self._t_next_mqtt:
            return
        self._write_leds((0, 1, 0))  # the connect below can take a few seconds
        self._silence()
        try:
            self.c.open()
            self.c.send_publish(pl.T_ESTADO, pl.EN_LINEA, qos=1, retain=True,
                                pid=self.c.next_pid())
            self.c.send_subscribe(pl.T_CMD, 1)
        except NET_ERRORS as e:
            self.c.close()
            wait = self.backoff.next()
            now = self._clock()
            self._t_next_mqtt = now + wait
            log("mqtt: fallo al conectar:", repr(e), "- reintento en", wait, "ms")
            return
        now = self._clock()
        # New connection, clean slate: control sends the light and the current
        # armado_id again when it sees en_linea.
        self.armado_id = None
        self.luz = None
        self.mqtt_up = True
        self.subscribed = False  # the backoff is reset once SUBACK arrives
        self._t_connected = now
        self._t_rx = now
        self._t_ping = now
        self._t_report = now - REPORT_MS
        log("mqtt conectado a", secrets.MQTT_HOST)

    def _lost(self, now, err):
        log("mqtt perdido:", repr(err))
        self.c.close()
        self.mqtt_up = False
        self.subscribed = False
        self.luz = None  # never show a stale colour
        self.armado_id = None  # ... nor press with a stale arming
        self._t_lost = now
        if self.outbox.pending:
            log("boton: pulsacion sin confirmar descartada")
        self.outbox.connection_lost()
        self._silence()
        wait = self.backoff.next()
        self._t_next_mqtt = now + wait
        log("mqtt: reintento en", wait, "ms")

    def _service(self, now):
        c = self.c
        for _ in range(8):
            ev = c.poll()
            if ev is None:
                break
            self._t_rx = now
            kind = ev[0]
            if kind == "msg":
                self._on_message(ev[1], ev[2], now)
            elif kind == "ack":
                if self.outbox.pending and ev[1] == self._btn_pid:
                    self.outbox.acked()
                    log("boton confirmado por el broker")
            elif kind == "suback":
                if ev[1] == 0x80:
                    raise OSError("mqtt: el broker RECHAZO la suscripcion a panel/cmd "
                                  "(SUBACK 0x80; revisar ACL del usuario)")
                self.subscribed = True
                self.backoff.reset()
                log("suscrito a panel/cmd")
        if not self.subscribed:
            # Without the subscription the panel cannot receive commands: it
            # must not look alive. Fail the connection and try again.
            if now - self._t_connected > SUBACK_TIMEOUT_MS:
                raise OSError("mqtt: sin SUBACK de panel/cmd en %d ms" % SUBACK_TIMEOUT_MS)
            return
        if now - self._t_rx > RX_TIMEOUT_MS:
            raise OSError("mqtt: broker en silencio")
        if now - self._t_ping >= PING_MS:
            self._t_ping = now
            c.send_ping()

        press = self.outbox.due(self.armado_id, now)
        if press is not None:
            c.send_publish(pl.T_BOTON, json.dumps(press), qos=1,
                           pid=self._btn_pid, dup=self.outbox.retransmit)
            self.outbox.sent(now)

        if now - self._t_report >= REPORT_MS:
            if now - self._t_report >= 2 * REPORT_MS:
                self._t_report = now
            else:
                self._t_report += REPORT_MS
            self.seq_latido += 1
            c.send_publish(pl.T_LATIDO, json.dumps(
                pl.latido_payload(self.seq_latido, now, self.mpu_ok)))
            if self.mpu_ok and self.vib.count:
                rms, peak = self.vib.result()
                self.seq_vib += 1
                c.send_publish(pl.T_VIBRACION, json.dumps(
                    pl.vibracion_payload(self.seq_vib, rms, peak)))
            gc.collect()  # every report: short and regular, never a long pause

    def _on_message(self, topic, msg, now):
        if topic != pl.T_CMD.encode():
            return
        cmd = pl.parse_cmd(msg)
        if cmd is None:
            log("cmd ignorado (no es JSON v1):", msg[:60])
            return
        if self.recent.seen(cmd["id"]):
            return
        if cmd["luz"] is not None:
            self.luz = cmd["luz"]
        self.armado_id = cmd["armado_id"]
        if cmd["buzzer"] is not None and self.buzz.start(cmd["buzzer"], now):
            self._buzz_guard()
        log("cmd", cmd["id"], "luz", cmd["luz"], "buzzer", cmd["buzzer"],
            "armado_id", cmd["armado_id"])

    # ---- outputs ---------------------------------------------------------------
    def _write_leds(self, gar):
        if gar != self._leds:
            self._leds = gar
            self.led_g.value(gar[0])
            self.led_a.value(gar[1])
            self.led_r.value(gar[2])

    def _outputs(self, now):
        self._write_leds(pl.light_pattern(self.luz, now, self.mqtt_up))
        hz = self.buzz.freq(now)
        if hz != self._buzz_hz:
            self._buzz_hz = hz
            if hz:
                self.pwm.freq(hz)
                self.pwm.duty_u16(BUZZ_DUTY)
            else:
                self.pwm.duty_u16(0)

    def _buzz_guard(self):
        """Arm the one-shot timer that cuts the tone even if the loop is stuck."""
        if self._buzz_timer is None:
            return
        try:
            self._buzz_timer.init(mode=machine.Timer.ONE_SHOT,
                                  period=self.buzz.total_ms() + BUZZ_MARGIN_MS,
                                  callback=self._buzz_cap)
        except Exception as e:
            log("zumbador: temporizador:", repr(e))

    def _buzz_cap(self, _timer):
        self.pwm.duty_u16(0)
        self.buzz.stop()
        self._buzz_hz = 0

    def _silence(self):
        """Buzzer off now, whatever was playing."""
        self.buzz.stop()
        self._buzz_hz = 0
        self.pwm.duty_u16(0)

    def stop(self, wdt_ms=None):
        """Outputs off, socket closed without DISCONNECT (broker sends the LWT)."""
        try:
            self.pwm.duty_u16(0)  # first, and on its own: nothing may skip it
        except Exception:
            pass
        if wdt_ms:
            try:
                machine.WDT(timeout=wdt_ms).feed()
            except Exception:
                pass
        try:
            self._silence()
            if self._buzz_timer is not None:
                self._buzz_timer.deinit()
            self._write_leds((0, 0, 0))
        except Exception:
            pass
        if self.c:
            self.c.close()
        self.mqtt_up = False


def run():
    panel = Panel()
    try:
        while True:
            panel.step()
            time.sleep_ms(1)
    except KeyboardInterrupt:
        # Development (mpremote, REPL). The watchdog cannot be stopped, so it
        # is stretched: the panel reboots by itself after WDT_DEV_MS.
        panel.stop(WDT_DEV_MS)
        print("panel detenido; reinicio automatico en", WDT_DEV_MS // 1000, "s")
    except Exception as e:
        # Any other way out of the loop: outputs off (buzzer first), then reset.
        panel.stop()
        sys.print_exception(e)
        time.sleep_ms(500)
        machine.reset()


if __name__ == "__main__":
    run()
