#!/usr/bin/env python3
"""End-to-end check over the real broker, against `fresadora-control --sim`.

Plays the dashboard (user `nodered`) and the panel (user `panel`), and drives
the simulator's cover/USB through `sim/cmd` (user `control`). Run on the Pi:

  sudo bash -c 'set -a; . /etc/fresadora/credenciales.env; python3 /opt/fresadora/tools/e2e_check.py'

Heartbeats: the real ESP32 is used when it is alive (the panel-loss check is then
skipped: unplug it by hand); otherwise the script fakes them.
Options: --fake-panel  kept for compatibility, no effect
         --host HOST   broker (default localhost)
Exit code 0 = every check passed. NEVER run against the real mill: it refuses unless
the service says it is the simulator (maquina/estado has "simulador": true).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt

R = "ibero/iot/alumno08/fresadora"
JOB = b"""(e2e air job)
G21
G90
G54
G0 Z10
G0 X0 Y0
G1 X10 Y0 F150
G1 X10 Y10
G1 X0 Y10
G1 X0 Y0
G1 X10 Y0
G1 X10 Y10
G1 X0 Y10
G1 X0 Y0
G0 Z10
M30
"""


class Client:
    def __init__(self, host, user, password, name):
        self.messages = []
        self.lock = threading.Condition()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"e2e-{name}-{os.getpid()}")
        self.client.username_pw_set(user, password)
        self.client.on_message = self._on_message
        self.client.on_connect = lambda c, u, f, rc, p=None: c.subscribe(f"{R}/#", qos=1)
        self.client.connect(host, 1883, 30)
        self.client.loop_start()

    def _on_message(self, client, userdata, message):
        text = message.payload.decode("utf-8", "replace")
        try:
            payload = json.loads(text)
        except ValueError:
            payload = text
        with self.lock:
            self.messages.append((message.topic[len(R) + 1:], payload, time.monotonic()))
            self.lock.notify_all()

    def publish(self, name, payload, qos=1):
        if not isinstance(payload, str):
            payload = json.dumps(payload)
        self.client.publish(f"{R}/{name}", payload, qos=qos).wait_for_publish(5)

    def wait(self, name, test, timeout=10.0, since=0):
        """First message on `name` (index >= since) that passes `test`."""
        deadline = time.monotonic() + timeout
        with self.lock:
            while True:
                for index, (topic, payload, _) in enumerate(self.messages):
                    if index >= since and topic == name and test(payload):
                        return payload
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                self.lock.wait(left)

    def mark(self):
        with self.lock:
            return len(self.messages)

    def last(self, name):
        with self.lock:
            for topic, payload, _ in reversed(self.messages):
                if topic == name:
                    return payload
        return None


class Check:
    def __init__(self):
        self.failed = 0

    def __call__(self, ok, text, detail=""):
        print(("  ok    " if ok else "  FAIL  ") + text + (f"  [{detail}]" if detail and not ok else ""))
        self.failed += 0 if ok else 1
        return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--fake-panel", action="store_true")
    parser.add_argument("--uploads", default="/var/lib/fresadora/subidas")
    args = parser.parse_args()
    env = os.environ
    ui = Client(args.host, "nodered", env["MQTT_NODERED_PASS"], "ui")
    panel = Client(args.host, "panel", env["MQTT_PANEL_PASS"], "panel")
    control = Client(args.host, "control", env["MQTT_CONTROL_PASS"], "sim")
    check = Check()
    time.sleep(1.5)

    pmark = [0]

    def cmd(group, accion, **fields):
        if accion in ("armar", "reanudar"):
            pmark[0] = panel.mark()
        ui.publish(f"{group}/cmd", {"v": 1, "id": str(uuid.uuid4()), "accion": accion, **fields})

    def sim(accion, **fields):
        control.publish("sim/cmd", {"accion": accion, **fields})

    def job_state(state, timeout=10.0, since=0):
        return ui.wait("trabajo/estado", lambda p: p.get("estado") == state, timeout, since)

    def event(tipo, timeout=10.0, since=0):
        return ui.wait("trabajo/evento", lambda p: p.get("tipo") == tipo, timeout, since)

    print("== service and simulator")
    check(ui.wait("servicio/control", lambda p: p == "en_linea", 5) is not None, "control service online")
    machine = ui.wait("maquina/estado", lambda p: isinstance(p, dict), 5)
    if not check(bool(machine and machine.get("simulador")), "service runs the SIMULATOR", str(machine)):
        print("refusing to continue: this script must never drive the real mill")
        return 2
    sim("cerrar_tapa"); sim("reconectar") if not machine.get("conectada") else None
    state = ui.last("trabajo/estado") or {}
    if state.get("estado") not in ("LISTO", None) or state.get("maquina_ocupada_sin_trabajo"):
        cmd("trabajo", "cancelar")
    check(job_state("LISTO", 30) is not None, "job state LISTO")
    check(ui.wait("maquina/estado", lambda p: p.get("lista"), 30) is not None, "machine ready")

    # A real ESP32 keeps beating whatever this script does, so it always wins over --fake-panel.
    real_panel = ui.wait("panel/latido", lambda p: True, 3.5) is not None
    print(f"== panel: {'real ESP32 heartbeats' if real_panel else 'heartbeats faked by this script'}")
    beating = threading.Event()
    beating.set()

    def beat():
        seq = 0
        while True:
            if beating.is_set() and not real_panel:
                seq += 1
                panel.publish("panel/latido", {"v": 1, "seq": seq, "uptime_ms": seq * 1000}, qos=0)
            time.sleep(1)
    threading.Thread(target=beat, daemon=True).start()
    check(ui.wait("trabajo/estado", lambda p: p.get("panel_en_linea"), 6, ui.mark() - 1 if real_panel else ui.mark())
          is not None or (ui.last("trabajo/estado") or {}).get("panel_en_linea"), "panel counts as online")

    def press(_since=None):
        armed = panel.wait("panel/cmd", lambda p: p.get("armado_id"), 5, pmark[0])
        pmark[0] = panel.mark()
        if not check(armed is not None, "panel received an armado_id"):
            return
        panel.publish("panel/boton", {"v": 1, "id": f"b-e2e-{uuid.uuid4().hex[:8]}",
                                      "armado_id": armed["armado_id"]})

    print("== library")
    uploads = Path(args.uploads)
    bad = JOB.replace(b"G0 X0 Y0", b"S7000\nG0 X0 Y0", 1)
    for name, data, expect_ok in (("e2e-malo.nc", bad, False), ("e2e-aire.nc", JOB, True)):
        path = uploads / f"{uuid.uuid4().hex}.nc"
        path.write_bytes(data)
        os.chmod(path, 0o664)
        sha = hashlib.sha256(data).hexdigest()
        mark = ui.mark()
        cmd("biblioteca", "validar", ruta=str(path), sha256=sha, nombre=name)
        reply = ui.wait("biblioteca/evento", lambda p: p.get("sha256") == sha, 15, mark)
        if expect_ok:
            check(bool(reply and reply.get("ok")), "valid file accepted", str(reply))
            check(bool(reply) and 28 <= reply.get("segundos_estimados", 0) <= 38, "time estimate about 32 s", str(reply))
        else:
            check(bool(reply) and reply.get("ok") is False
                  and reply.get("motivo") == "código no permitido: S7000", "S7000 rejected with reason", str(reply))
    good = sha

    print("== anti-goals: nothing starts without the button")
    mark = ui.mark()
    panel.publish("panel/boton", {"v": 1, "id": f"b-e2e-{uuid.uuid4().hex[:8]}", "armado_id": None})
    ui.publish("panel/boton", {"v": 1, "id": "b-e2e-forged", "armado_id": "x"})   # ACL must drop this
    time.sleep(1.5)
    check((ui.last("trabajo/estado") or {}).get("estado") == "LISTO", "button without arming does nothing")
    mark = ui.mark()
    cmd("trabajo", "armar", archivo_sha256=good)
    check(job_state("ARMADO", 8, mark) is not None, "armed from the dashboard")
    time.sleep(2)
    check((ui.last("trabajo/estado") or {}).get("estado") == "ARMADO", "armed job waits for the button")
    forged = control.wait("panel/boton", lambda p: p.get("id") == "b-e2e-forged", 0.1)
    check(forged is None, "dashboard user cannot publish a button press (ACL)")

    print("== full job")
    press(mark)
    check(job_state("CORTANDO", 5, mark) is not None, "button starts the job")
    check(panel.wait("panel/cmd", lambda p: p.get("luz") == "rojo", 5, pmark[0]) is not None, "panel light red")
    check(ui.wait("trabajo/progreso", lambda p: p.get("fraccion", 0) > 0, 8, mark) is not None, "progress reported")
    check(event("terminado", 60, mark) is not None, "job finished")
    check(job_state("LISTO", 5, mark) is not None, "back to LISTO")

    print("== cover, pause, resume, panel loss, cancel")
    mark = ui.mark()
    cmd("trabajo", "armar", archivo_sha256=good)
    job_state("ARMADO", 8, mark)
    press(mark)
    check(job_state("CORTANDO", 5, mark) is not None, "second job cutting")
    time.sleep(1.5)
    mark = ui.mark()
    sim("abrir_tapa")
    paused = ui.wait("trabajo/estado", lambda p: p.get("estado") == "PAUSADO", 4, mark)
    check(bool(paused) and paused.get("motivo") == "tapa", "open cover pauses the job", str(paused))
    mark = ui.mark()
    cmd("trabajo", "reanudar")
    refusal = event("rechazado", 4, mark)
    check(bool(refusal) and refusal["detalle"].get("motivo") == "tapa_abierta", "resume refused with the cover open")
    sim("cerrar_tapa")
    check(ui.wait("trabajo/estado", lambda p: p.get("puede_reanudar"), 4, mark) is not None, "resume offered after closing")
    mark = ui.mark()
    cmd("trabajo", "reanudar")
    check(job_state("ARMADO", 5, mark) is not None, "resume arms again")
    press(mark)
    check(job_state("CORTANDO", 5, mark) is not None, "button resumes")
    time.sleep(1)
    mark = ui.mark()
    cmd("trabajo", "pausar")
    paused = ui.wait("trabajo/estado", lambda p: p.get("estado") == "PAUSADO", 5, mark)
    check(bool(paused) and paused.get("motivo") == "usuario", "pause from the dashboard", str(paused))
    check(ui.wait("maquina/estado", lambda p: p.get("palabra", 0) & 0x20, 5, mark) is not None,
          "the mill reports the pause")
    mark = ui.mark()
    cmd("trabajo", "reanudar")
    job_state("ARMADO", 5, mark)
    press(mark)
    check(job_state("CORTANDO", 5, mark) is not None, "button resumes after a dashboard pause")
    if real_panel:
        print("  skip  panel loss (real ESP32: unplug it by hand to test)")
    else:
        time.sleep(1)
        mark = ui.mark()
        beating.clear()
        began = time.monotonic()
        paused = ui.wait("trabajo/estado", lambda p: p.get("estado") == "PAUSADO", 6, mark)
        took = time.monotonic() - began
        check(bool(paused) and paused.get("motivo") == "panel" and took < 4.5,
              f"panel loss pauses within ~3 s ({took:.1f} s)", str(paused))
        beating.set()
    if (ui.last("trabajo/estado") or {}).get("estado") != "PAUSADO":
        mark = ui.mark()
        cmd("trabajo", "pausar")
        job_state("PAUSADO", 5, mark)
    mark = ui.mark()
    cmd("trabajo", "cancelar")
    check(event("cancelado", 8, mark) is not None, "cancel")
    check(job_state("LISTO", 8, mark) is not None, "LISTO after cancel")
    check(ui.wait("maquina/estado", lambda p: p.get("lista"), 10, mark) is not None
          or (ui.last("maquina/estado") or {}).get("lista"), "machine idle after cancel")

    print("== machine setup")
    before = (ui.last("maquina/estado") or {}).get("posicion_mm")
    mark = ui.mark()
    cmd("maquina", "jog", eje="x", mm=1)
    moved = ui.wait("maquina/estado", lambda p: before and p.get("posicion_mm")
                    and abs(p["posicion_mm"][0] - before[0] - 1) < 0.01, 5, mark)
    check(moved is not None, "jog X +1 mm", f"{before} -> {(ui.last('maquina/estado') or {}).get('posicion_mm')}")
    cmd("maquina", "jog", eje="x", mm=-1)
    time.sleep(1)

    print("== USB loss")
    mark = ui.mark()
    cmd("trabajo", "armar", archivo_sha256=good)
    job_state("ARMADO", 8, mark)
    press(mark)
    job_state("CORTANDO", 5, mark)
    time.sleep(1)
    mark = ui.mark()
    sim("desconectar")
    check(event("falla", 5, mark) is not None, "unplugged mill fails the job")
    check(job_state("FALLA", 5, mark) is not None, "state FALLA")
    sim("reconectar")
    check(job_state("LISTO", 20, mark) is not None, "LISTO again after the mill returns and homes")
    time.sleep(2)
    check((ui.last("trabajo/estado") or {}).get("estado") == "LISTO", "the job is not resumed")

    print("== journal replay")
    ids = [p["id"] for t, p, _ in ui.messages if t == "trabajo/evento" and p.get("trabajo_id")]
    mark = ui.mark()
    cmd("trabajo", "reenviar_diario", trabajos=3)
    time.sleep(2)
    replayed = [p["id"] for t, p, _ in ui.messages[mark:] if t == "trabajo/evento"]
    check(bool(replayed) and set(ids) <= set(replayed) | set(ids[:-40]) and len(set(replayed) & set(ids)) >= 5,
          "journal replay republishes the same event ids", f"{len(replayed)} replayed")

    cmd("biblioteca", "borrar", sha256=good)
    print(f"\n{'ALL CHECKS PASSED' if not check.failed else str(check.failed) + ' CHECK(S) FAILED'}")
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
