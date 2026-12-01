#!/usr/bin/env python3
"""Host-side stand-in for the ESP32 panel (CPython + paho-mqtt 2.x).

Speaks the same MQTT contract as main.py, reusing panel_logic.py: retained
`en_linea` + LWT `desconectado` on panel/estado, latido and (fake) vibracion
every second, and a button that answers with the last armado_id received on
panel/cmd. Lets control and the dashboard be tested without the hardware.

    PANEL_MQTT_PASS=... python3 esp32/panel_sim.py --host 192.168.100.113
    (Enter = press the button, "v 0.4" = vibration level in g, "q" = quit)

Do not run it while the real panel is on: both would publish latido.
"""
import argparse
import json
import math
import os
import random
import sys
import threading
import time

# Keep this directory at the END of sys.path: it holds a MicroPython
# "secrets.py" that must not shadow the standard library module.
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != _HERE] + [_HERE]

import paho.mqtt.client as mqtt  # noqa: E402

import panel_logic as pl  # noqa: E402


def now_ms():
    return int(time.monotonic() * 1000)


class PanelSim:
    def __init__(self, args):
        self.args = args
        self.t0 = now_ms()
        self.lock = threading.Lock()
        self.connected = False
        self.luz = None
        self.armado_id = None
        self.recent = pl.RecentIds()
        self.outbox = pl.ButtonOutbox("sim%06x" % random.getrandbits(24))
        self.seq_latido = 0
        self.seq_vib = 0
        self.vib_level = args.vib
        self.auto_press_at = None
        self.stop = threading.Event()

        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=args.client_id)
        if args.user:
            c.username_pw_set(args.user, args.password)
        c.will_set(pl.T_ESTADO, pl.DESCONECTADO, qos=1, retain=True)
        c.on_connect = self.on_connect
        c.on_disconnect = self.on_disconnect
        c.on_message = self.on_message
        c.reconnect_delay_set(min_delay=1, max_delay=15)
        self.c = c

    def say(self, *a):
        print("[%7.1f]" % ((now_ms() - self.t0) / 1000.0), *a, flush=True)

    # ---- MQTT callbacks (paho thread) --------------------------------------
    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            self.say("conexion rechazada:", reason_code)
            return
        client.publish(pl.T_ESTADO, pl.EN_LINEA, qos=1, retain=True)
        client.subscribe(pl.T_CMD, qos=1)
        with self.lock:
            self.connected = True
            self.luz = None
            self.armado_id = None   # like main.py: control sends it again
            self.auto_press_at = None
        self.say("conectado a", self.args.host, "como", self.args.user or "(anonimo)")

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        with self.lock:
            self.connected = False
            self.luz = None
            self.armado_id = None   # like main.py: never press with a stale arming
            self.auto_press_at = None
        self.outbox.connection_lost()
        self.say("desconectado del broker:", reason_code, "- luz: ambar intermitente")

    def on_message(self, client, userdata, msg):
        cmd = pl.parse_cmd(msg.payload)
        if cmd is None:
            self.say("cmd ignorado (no es JSON v1):", msg.payload[:60])
            return
        if self.recent.seen(cmd["id"]):
            self.say("cmd duplicado ignorado:", cmd["id"])
            return
        with self.lock:
            if cmd["luz"] is not None:
                self.luz = cmd["luz"]
            new_arming = cmd["armado_id"] is not None and cmd["armado_id"] != self.armado_id
            self.armado_id = cmd["armado_id"]
            if new_arming and self.args.auto_press is not None:
                self.auto_press_at = now_ms() + int(self.args.auto_press * 1000)
        self.say("cmd: luz=%s buzzer=%s armado_id=%s" % (cmd["luz"], cmd["buzzer"], cmd["armado_id"]))
        if cmd["buzzer"]:
            self.say("  buzzer:", " ".join("%dHz/%dms" % n for n in pl.BUZZ[cmd["buzzer"]]))

    # ---- panel behaviour ---------------------------------------------------------
    def press(self):
        with self.lock:
            connected = self.connected
            armado_id = self.armado_id
        if not connected:
            self.say("boton: sin broker, pulsacion descartada")
            return
        t = now_ms()
        self.outbox.press(armado_id, t)
        payload = self.outbox.due(armado_id, t)
        self.outbox.acked()  # paho takes care of the QoS 1 retries
        self.c.publish(pl.T_BOTON, json.dumps(payload), qos=1)
        self.say("boton ->", json.dumps(payload))

    def tick(self):
        """Once per second: latido and vibracion."""
        with self.lock:
            connected = self.connected
            level = self.vib_level
        if not connected:
            return
        mpu = not self.args.no_mpu
        self.seq_latido += 1
        self.c.publish(pl.T_LATIDO, json.dumps(
            pl.latido_payload(self.seq_latido, now_ms() - self.t0, mpu)), qos=0)
        if mpu:
            w = pl.VibrationWindow()
            for i in range(200):  # one second of fake 200 Hz samples
                noise = random.gauss(0.0, 0.004)
                wobble = level * math.sqrt(2) * math.sin(2 * math.pi * 37 * i / 200.0)
                w.add(0.0, 0.0, 1.0 + wobble + noise)
            rms, peak = w.result()
            self.seq_vib += 1
            self.c.publish(pl.T_VIBRACION, json.dumps(
                pl.vibracion_payload(self.seq_vib, rms, peak)), qos=0)

    def stdin_loop(self):
        for line in sys.stdin:
            line = line.strip()
            if line == "":
                self.press()
            elif line in ("q", "quit", "salir"):
                self.stop.set()
                return
            elif line.startswith("v"):
                try:
                    with self.lock:
                        self.vib_level = float(line[1:].strip())
                    self.say("vibracion simulada:", self.vib_level, "g rms")
                except ValueError:
                    self.say("uso: v 0.4")
            else:
                self.say("Enter = boton, 'v 0.4' = vibracion, 'q' = salir")

    def run(self):
        a = self.args
        self.c.connect_async(a.host, a.port, keepalive=10)
        self.c.loop_start()
        if not a.no_stdin and sys.stdin is not None and sys.stdin.isatty():
            threading.Thread(target=self.stdin_loop, daemon=True).start()
            self.say("Enter = boton, 'v 0.4' = vibracion, 'q' = salir, Ctrl-C = cortar sin avisar (LWT)")
        press_at = [now_ms() + int(s * 1000) for s in (a.press or [])]
        end = now_ms() + int(a.duration * 1000) if a.duration else None
        next_tick = now_ms()
        hard = False
        try:
            while not self.stop.is_set():
                t = now_ms()
                if t >= next_tick:
                    next_tick += 1000
                    if t - next_tick > 2000:
                        next_tick = t + 1000
                    self.tick()
                for p in [p for p in press_at if t >= p]:
                    press_at.remove(p)
                    self.press()
                with self.lock:
                    auto = self.auto_press_at is not None and t >= self.auto_press_at
                    if auto:
                        self.auto_press_at = None
                if auto:
                    self.press()
                if end is not None and t >= end:
                    break
                time.sleep(0.02)
        except KeyboardInterrupt:
            hard = True
        if hard or a.hard_exit:
            # Like pulling the plug: close the socket without DISCONNECT so the
            # broker publishes the last will.
            self.say("corte sin DISCONNECT: el broker publicara 'desconectado' (LWT)")
            self.c.loop_stop()
            sock = self.c.socket()
            if sock is not None:
                sock.close()
        else:
            # Clean exit: say goodbye explicitly (a clean DISCONNECT sends no LWT).
            info = self.c.publish(pl.T_ESTADO, pl.DESCONECTADO, qos=1, retain=True)
            try:
                info.wait_for_publish(timeout=3)
            except Exception:
                pass
            self.c.disconnect()
            self.c.loop_stop()
            self.say("fin")


def main(argv=None):
    env = os.environ.get
    ap = argparse.ArgumentParser(description="Simulador del panel ESP32 de la fresadora (MQTT).")
    ap.add_argument("--host", default=env("PANEL_MQTT_HOST", "192.168.100.113"))
    ap.add_argument("--port", type=int, default=int(env("PANEL_MQTT_PORT", "1883")))
    ap.add_argument("--user", default=env("PANEL_MQTT_USER", "panel"))
    ap.add_argument("--password", default=env("PANEL_MQTT_PASS", ""),
                    help="mejor por la variable PANEL_MQTT_PASS")
    ap.add_argument("--client-id", default=env("PANEL_MQTT_CLIENT_ID", "panel-sim"))
    ap.add_argument("--press", type=float, action="append", metavar="S",
                    help="pulsar el boton S segundos despues de arrancar (repetible)")
    ap.add_argument("--auto-press", type=float, metavar="S",
                    help="pulsar solo S segundos despues de cada armado_id nuevo")
    ap.add_argument("--duration", type=float, default=0, metavar="S",
                    help="terminar despues de S segundos (0 = hasta Ctrl-C)")
    ap.add_argument("--vib", type=float, default=0.02, help="vibracion simulada, g rms (default 0.02)")
    ap.add_argument("--no-mpu", action="store_true", help="simular panel sin MPU-6050 (sin vibracion)")
    ap.add_argument("--no-stdin", action="store_true", help="no leer el teclado")
    ap.add_argument("--hard-exit", action="store_true",
                    help="al terminar, cortar sin DISCONNECT (prueba del LWT)")
    args = ap.parse_args(argv)
    PanelSim(args).run()


if __name__ == "__main__":
    main()
