# Autonomous run log (2026-12-01, ~01:00 to ~11:30)

Working branch: `demo-impl` (pushed to origin). Mill NOT connected: everything runs against the simulator.
Local venv: `~/fresadora-venv` (pyusb, paho-mqtt, matplotlib, mpremote, esptool, pymysql).
Pi: `ssh pi-iot` (key `~/.ssh/id_ed25519_pi_claude`, temporary NOPASSWD sudo in `/etc/sudoers.d/90-claude-temp`).
Secrets on the Pi: `/etc/fresadora/credenciales.env` (root, 600): MQTT passwords for `control`, `nodered`, `panel`, dashboard user/password.

## When you are back: do this, in order

1. **Read the two warnings before wiring the panel** (`esp32/README.md`, top of the wiring section):
   measure the buzzer's resistance (under ~200 ohm: do not feed it from 3V3) and add the button
   pull-up + 100 nF. Then wire and run `esp32/PRUEBA-EN-BANCO.md` (15 min).
2. **Mill spike from the Pi** (20 min): `docs/HANDOFF-srm20.md`, section "Linux / Pi results".
   This is the gate: `pyusb` has never talked to the mill. Write the results into that table.
3. **Switch the service to the real mill**: in `/etc/fresadora/control.env` set `FRESADORA_ARGS=`
   (empty), `sudo systemctl restart fresadora-control`. The dashboard's SIM badge disappears.
4. **Rehearsal**: `docs/demo-checklist.md` (twice, first without a tool).
5. **PCB** (stretch): measure the DevKit and check the silkscreen as listed in `pcb/README.md`
   (row spacing is ASSUMED 25.4 mm and the row side is unverified), regenerate with
   `pcb/panel/build.sh --row <mm>`, then mill from the dashboard.
6. **Clean up access**: remove `/etc/sudoers.d/90-claude-temp` on the Pi and the `claude-temp-pi`
   line in the Pi's `~/.ssh/authorized_keys`; `~/.ssh/id_ed25519_pi_claude*` and the `pi-iot`
   entry in `~/.ssh/config` on the laptop can go too.
7. Optional: copy `docs/propuestas/ci-tests.yml` to `.github/workflows/tests.yml` (needs a token
   with the `workflow` scope), and open a PR from `demo-impl` to `main`.

Dashboard: `http://192.168.100.113:1880/dashboard/fresadora-trabajo`; user and password are
`DASHBOARD_USER` / `DASHBOARD_PASS` in `/etc/fresadora/credenciales.env` on the Pi
(`sudo cat /etc/fresadora/credenciales.env`).

## State (final, 06:30)

Work stopped from about 02:33 to 05:40: the account's usage limit was reached.

| Item | State | Notes |
|---|---|---|
| Task 1 work origin | done | |
| Task 2 pyusb transport | done | one USB packet at a time, bounded by a total deadline |
| Task 3 pi_spike.py | script done | hardware steps are the user's |
| Task 4 simulator | done | |
| Task 5 gcode + states | done | G-code is rebuilt in canonical form; strict about ambiguous text |
| Task 6 contract + journal | done | job ids never reused |
| Task 7 service | done | 168 tests; `control/tools/e2e_check.py` passes on the Pi against `--sim` (last run 05:50, including the panel-loss check: job paused 3.0 s after heartbeats stopped) |
| Task 8 broker/DB/service | done on the Pi | service runs with `FRESADORA_ARGS=--sim` |
| Task 9 ESP32 | done + reviewed + fixed | 69 host tests; board online; nothing wired, so LEDs/buzzer/MPU/button untested on hardware |
| Task 10 Node-RED | done, two UI passes, deployed | `node-red/tools/prueba_tablero.mjs`: 39/39 in Chrome and Firefox, 53/53 second-pass checks; not tried on a real phone |
| Task 11 checklist | `docs/demo-checklist.md` written | rehearsal is the user's |
| Task 12 probe | code + tests + `sondear` command | bench steps are the user's |
| Task 13 PCB | draft done | assumptions in `pcb/README.md` |
| Reviews | control/ and esp32/ reviewed independently, findings fixed | open hardware questions in `docs/HANDOFF-srm20.md` |

Extras beyond the plan: `maquina/cmd override`, alert-only vibration threshold
(`VIBRATION_ALERT_G`, off), orphan-job handling ("Liberar máquina"), `biblioteca/cmd borrar`,
pause/cancel verified against the mill's status with retries, CI workflow proposal
(`docs/propuestas/ci-tests.yml`), bench checklist for the panel, dashboard login that also
covers the Dashboard 2.0 socket.

Local extra venv made by the PCB agent: `~/fresadora-pcb-venv` (pcbnew + shapely).

Checks added on the Pi: `sudo python3 /opt/fresadora/tools/doctor.py` (read-only health check
before the demo). pyusb has a working libusb backend on the Pi as user `fresadora` and reports
"no SRM-20 found" cleanly with no mill.

Test data cleaned at 05:52 and 06:00: `fr_trabajo`, `fr_evento`, `fr_lectura` emptied; the test
journal moved to `/var/lib/fresadora/diario-pruebas-20261201/` (delete it when convenient). The
library keeps 5 files (two air tests, three panel PCB jobs). The next job id is 35 or later:
ids are never reused.

Not done: running the service in real-mill mode with no mill attached (the permission system
declined switching `FRESADORA_ARGS` away from `--sim`; that path is covered by unit tests only).

`docs/ARQUITECTURA.md` is now version 0.3, rewritten from the code (contract, states, data,
safety, deployment, validation, risks); its 7 Mermaid diagrams render.

Known gap to decide: the course MQTT user from the earlier practices keeps access to every
topic (`#`), so a client logged in as that user could publish `panel/boton`. The ACL keeps it
that way on purpose so Práctica 3 keeps working. Restricting it to its own topics closes the
gap but needs the list of topics that practice uses.

Third dashboard pass done (06:25): Biblioteca groups the steps of a PCB (`<placa>_<n>_<qué>.nc`) in milling order with done marks, a "Siguiente" highlight and tool-change reminders; 26/26 checks plus the main scenario 39/39.

Final check at 06:30: 168 control tests and 69 esp32 tests pass; `doctor.py` reports everything ready with two expected warnings (simulator mode, no MPU-6050 wired). History tables are empty and the library holds 5 files.

Ideas not started (for later): open a PR from `demo-impl` to `main`; restrict the old course MQTT user; try the dashboard on a real phone; slides for the demo.

## Changes made on the Pi (to review / undo)

- `/etc/mosquitto/conf.d/fresadora.conf` + `/etc/mosquitto/fresadora.acl` (Ordenmoria keeps `#`); users `control`, `nodered`, `panel` added to `/etc/mosquitto/passwd` (backup `passwd.bak-fresadora`).
- MariaDB `iot08`: tables `fr_archivo`, `fr_trabajo`, `fr_evento`, `fr_lectura`; grants to `iot08@localhost`.
- System user/group `fresadora`; `ordenmoria` added to group `fresadora`; `/var/lib/fresadora/{trabajos,diario,subidas}`; `/etc/fresadora/`.
- Node-RED: 76 `fr_*` nodes merged into `~/.node-red/flows.json` (the 142 original nodes untouched), `fr_broker` credential in `flows_cred.json`, one marked block appended to `settings.js` (`httpNodeAuth`, socket check, upload limit; file mode now 600). Original state: `~/.node-red/backup-fresadora-20261201-013844/`. `nodered` was restarted several times.
- `fresadora-control` systemd service installed (`/opt/fresadora`, `/etc/fresadora/control.env`, udev rule `/etc/udev/rules.d/99-srm20.rules`), running in simulator mode.
- ESP32: erased and flashed with MicroPython 1.29.0 + the panel firmware.
- apt: Debian package lists were empty (0-byte files); removed and re-fetched. Installed `python3-usb`, `python3-matplotlib`.

## Pendiente del usuario

- Remove `/etc/sudoers.d/90-claude-temp` and the `claude-temp-pi` line in the Pi's `~/.ssh/authorized_keys` when done.
- Task 3 hardware spike on the real mill (steps 2-6), Task 11 rehearsal, Task 12 step 5, Task 13 steps 1 and 4.

## Decisions / deviations

- Event action is a 5-tuple `("event", tipo, severidad, detalle, trabajo_id)` (the plan had 4).
- Commands use the field `accion`; job state payload carries `condiciones`, `expira_en_s`,
  `puede_reanudar`, `maquina_ocupada_sin_trabajo` for the UI.
- Cancel is done by the service (`0x0270`, `0x0272`, then `0x0271` when the mill shows `0x4000`
  and the cover is closed) instead of `Machine.cancel()`, which would fail with the cover open.
- On restart with a job still on the mill, the service pauses it (never leaves it cutting alone).

- `fr_trabajo.id` is assigned by control (journal is the source of truth), not AUTO_INCREMENT.
- `fr_archivo` has extra columns `ancho_mm`, `alto_mm`, `z_min_mm` for the library UI.
