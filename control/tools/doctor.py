#!/usr/bin/env python3
"""Revisión rápida antes de la demo. Correr EN la Pi:

    sudo python3 /opt/fresadora/tools/doctor.py

No mueve nada ni cambia nada: sólo mira servicios, broker, base de datos, panel,
fresadora y tablero, y dice qué falta. Código de salida 0 = todo listo.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

R = "ibero/iot/alumno08/fresadora"
CRED = Path("/etc/fresadora/credenciales.env")
ENV = Path("/etc/fresadora/control.env")
problems = 0
warnings = 0


def line(mark: str, text: str, hint: str = "") -> None:
    print(f"  {mark}  {text}" + (f"\n        -> {hint}" if hint else ""))


def ok(condition: bool, text: str, hint: str = "") -> bool:
    global problems
    if condition:
        line("ok   ", text)
    else:
        problems += 1
        line("FALTA", text, hint)
    return bool(condition)


def warn(text: str, hint: str = "") -> None:
    global warnings
    warnings += 1
    line("aviso", text, hint)


def run(*args: str, timeout: float = 10) -> tuple[int, str]:
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return done.returncode, (done.stdout + done.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)


def read_env(path: Path) -> dict:
    values = {}
    try:
        for row in path.read_text().splitlines():
            if "=" in row and not row.lstrip().startswith("#"):
                key, value = row.split("=", 1)
                values[key.strip()] = value.strip()
    except OSError:
        pass
    return values


def retained(user: str, password: str, seconds: float = 4.0) -> dict:
    """Everything seen on the fresadora topics during a few seconds."""
    code, out = run("mosquitto_sub", "-h", "localhost", "-u", user, "-P", password, "-t", f"{R}/#",
                    "-v", "-W", str(int(seconds)), timeout=seconds + 5)
    seen: dict[str, list] = {}
    for row in out.splitlines():
        topic, _, payload = row.partition(" ")
        if not topic.startswith(R):
            continue
        try:
            value = json.loads(payload)
        except ValueError:
            value = payload
        seen.setdefault(topic[len(R) + 1:], []).append(value)
    return seen


def main() -> int:
    if os.geteuid() != 0:
        print("Corre con sudo (lee /etc/fresadora).")
        return 2
    cred, env = read_env(CRED), read_env(ENV)
    simulated = "--sim" in env.get("FRESADORA_ARGS", "")

    print("== Servicios")
    for unit in ("mosquitto", "mariadb", "nodered", "fresadora-control"):
        code, out = run("systemctl", "is-active", unit)
        ok(out == "active", f"{unit} activo", f"sudo systemctl start {unit}; journalctl -u {unit} -n 30")
    code, out = run("systemctl", "is-enabled", "fresadora-control")
    ok(out == "enabled", "fresadora-control arranca solo al encender", "sudo systemctl enable fresadora-control")

    print("== Modo")
    if simulated:
        warn("fresadora-control está en modo SIMULADOR (ninguna fresadora se mueve)",
             "para la demo real: en /etc/fresadora/control.env deja FRESADORA_ARGS= vacío y "
             "sudo systemctl restart fresadora-control")
    else:
        line("ok   ", "fresadora-control usa la fresadora real")

    print("== Fresadora por USB")
    found = False
    for device in Path("/sys/bus/usb/devices").glob("*"):
        try:
            if ((device / "idVendor").read_text().strip() == "0b75"
                    and (device / "idProduct").read_text().strip() == "039f"):
                found = True
        except OSError:
            continue
    if simulated and not found:
        line("--   ", "SRM-20 no conectada (no hace falta en modo simulador)")
    else:
        ok(found, "SRM-20 visible en el USB de la Pi (0b75:039f)", "revisa el cable USB y que esté encendida")
    ok(Path("/etc/udev/rules.d/99-srm20.rules").exists(), "regla udev instalada",
       "sudo ./deploy/install.sh desde control/")
    code, out = run("lsmod")
    if "usblp" in out and found:
        warn("el módulo usblp está cargado; fresadora-control lo desconecta al abrir",
             "si falla con 'Resource busy': echo 'blacklist usblp' | sudo tee /etc/modprobe.d/no-usblp.conf")

    print("== Broker")
    if not ok(bool(cred.get("MQTT_CONTROL_PASS")), f"credenciales en {CRED}"):
        return 1
    seen = retained("control", cred["MQTT_CONTROL_PASS"])
    ok(seen.get("servicio/control", [""])[-1] == "en_linea", "servicio de control en línea en MQTT",
       "journalctl -u fresadora-control -n 30")
    code, out = run("mosquitto_pub", "-h", "localhost", "-u", "nodered", "-P", cred.get("MQTT_NODERED_PASS", ""),
                    "-t", f"{R}/doctor/prueba", "-m", "x")
    ok(code == 0, "usuario nodered entra al broker")
    code, out = run("mosquitto_pub", "-h", "localhost", "-u", "panel", "-P", "contraseña-incorrecta",
                    "-t", f"{R}/panel/latido", "-m", "x")
    ok(code != 0, "el broker rechaza contraseñas incorrectas")
    ok(Path("/etc/mosquitto/fresadora.acl").exists(), "ACL instalada")

    print("== Máquina y trabajo (según el servicio)")
    machine = (seen.get("maquina/estado") or [{}])[-1]
    job = (seen.get("trabajo/estado") or [{}])[-1]
    if isinstance(machine, dict) and machine:
        ok(machine.get("conectada") is True, "fresadora conectada al servicio",
           "enciéndela y espera ~10 s a que termine su inicio")
        ok(machine.get("tapa") == "cerrada", "tapa cerrada")
        if machine.get("conectada"):
            ok(bool(machine.get("lista")), f"fresadora lista ({machine.get('descripcion')})")
            feed, spindle = machine.get("override_avance"), machine.get("override_husillo")
            if (feed, spindle) != (100, 100):
                warn(f"porcentajes en avance {feed} % / husillo {spindle} % (vuelven a 100 al armar)")
            if machine.get("origen_mm"):
                line("     ", f"origen de trabajo: {machine['origen_mm']} mm (máquina)")
    else:
        ok(False, "el servicio publica maquina/estado")
    if isinstance(job, dict) and job:
        ok(job.get("estado") == "LISTO", f"trabajo en LISTO (ahora: {job.get('estado')})")
        if job.get("maquina_ocupada_sin_trabajo"):
            warn("la fresadora tiene un trabajo sin supervisión", "usa 'Liberar máquina' en el tablero")

    print("== Panel ESP32")
    beats = seen.get("panel/latido", [])
    ok(len(beats) >= 2, f"latidos del panel ({len(beats)} en 4 s)",
       "revisa la alimentación del ESP32 y que esté en la red IoT-08")
    ok(seen.get("panel/estado", [""])[-1] == "en_linea", "panel/estado = en_linea")
    if beats and isinstance(beats[-1], dict):
        if beats[-1].get("mpu") is False:
            warn("el panel no detecta el MPU-6050 (no habrá gráfica de vibración)",
                 "revisa SDA=21, SCL=22, VCC y GND")
        elif not seen.get("panel/vibracion"):
            warn("no llegan lecturas de vibración")

    print("== Base de datos")
    code, out = run("mariadb", "iot08", "-N", "-e", "SHOW TABLES LIKE 'fr\\_%'")
    ok(code == 0 and len(out.split()) == 4, "las 4 tablas fr_ existen", "sudo mariadb iot08 < db/schema.sql")
    code, out = run("mariadb", "iot08", "-N", "-e",
                    "SELECT (SELECT COUNT(*) FROM fr_archivo), (SELECT COUNT(*) FROM fr_trabajo), "
                    "(SELECT COUNT(*) FROM fr_evento)")
    if code == 0:
        files, jobs, events = out.split()
        line("     ", f"{files} archivos, {jobs} trabajos, {events} eventos")
        if files == "0":
            warn("la biblioteca está vacía", "sube jobs/air-test.nc desde el tablero")

    print("== Tablero")
    try:
        urllib.request.urlopen("http://localhost:1880/dashboard/fresadora-trabajo", timeout=5)
        ok(False, "el tablero pide contraseña", "falta httpNodeAuth: corre node-red/deploy.sh")
    except urllib.error.HTTPError as error:
        ok(error.code == 401, "el tablero responde y pide contraseña")
    except OSError as error:
        ok(False, f"Node-RED responde en el puerto 1880 ({error})", "sudo systemctl restart nodered")
    if cred.get("DASHBOARD_USER") and cred.get("DASHBOARD_PASS"):
        manager = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        manager.add_password(None, "http://localhost:1880/", cred["DASHBOARD_USER"], cred["DASHBOARD_PASS"])
        opener = urllib.request.build_opener(urllib.request.HTTPBasicAuthHandler(manager))
        try:
            with opener.open("http://localhost:1880/fresadora/api/estado", timeout=5) as reply:
                ok(reply.status == 200, "la contraseña del tablero funciona")
        except OSError as error:
            ok(False, f"la contraseña del tablero funciona ({error})")
    code, out = run("ip", "-br", "addr", "show", "wlan1")
    ok("192.168.100.113" in out, "red IoT-08 (wlan1) con 192.168.100.113")

    print("== Sistema")
    free = shutil.disk_usage("/var/lib/fresadora").free / 1e9
    ok(free > 0.5, f"espacio libre {free:.1f} GB")
    code, out = run("timedatectl", "show", "-p", "NTPSynchronized", "--value")
    if out != "yes":
        warn("el reloj no está sincronizado por NTP (las horas del historial pueden estar corridas)")
    for folder in ("trabajos", "diario", "subidas"):
        path = Path("/var/lib/fresadora") / folder
        ok(path.is_dir() and path.group() == "fresadora", f"/var/lib/fresadora/{folder}")

    print()
    if problems:
        print(f"{problems} cosa(s) por arreglar, {warnings} aviso(s).")
    else:
        print(f"Todo listo ({warnings} aviso(s)). Tablero: http://192.168.100.113:1880/dashboard/fresadora-trabajo")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
