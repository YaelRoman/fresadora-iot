# Autonomous run log (2026-12-01, ~01:00 to ~11:30)

Working branch: `demo-impl` (pushed to origin). Mill NOT connected: everything runs against the simulator.
Local venv: `~/fresadora-venv` (pyusb, paho-mqtt, matplotlib, mpremote, esptool, pymysql).
Pi: `ssh pi-iot` (key `~/.ssh/id_ed25519_pi_claude`, temporary NOPASSWD sudo in `/etc/sudoers.d/90-claude-temp`).
Secrets on the Pi: `/etc/fresadora/credenciales.env` (root, 600): MQTT passwords for `control`, `nodered`, `panel`, dashboard user/password.

## State (updated 02:25)

| Item | State | Notes |
|---|---|---|
| Task 1 work origin | done | |
| Task 2 pyusb transport | done | writes one USB packet at a time so the accepted count is exact |
| Task 3 pi_spike.py | script done | hardware steps are the user's: `docs/HANDOFF-srm20.md` "Linux / Pi results" |
| Task 4 simulator | done | byte mode for tests, realtime mode for `--sim` |
| Task 5 gcode + states | done | |
| Task 6 contract + journal | done | |
| Task 7 service | done | 168 tests; `control/tools/e2e_check.py` passes on the Pi against `--sim` |
| Task 8 broker/DB/service | done on the Pi | service runs with `FRESADORA_ARGS=--sim` |
| Task 9 ESP32 | done | MicroPython 1.29.0 flashed, board online (latido, LWT, reconnect verified); nothing wired, so LEDs/buzzer/MPU/button untested on hardware |
| Task 10 Node-RED | agent running | |
| Task 11 checklist | `docs/demo-checklist.md` written | rehearsal is the user's |
| Task 12 probe | code + tests done, `sondear` command in the service | bench steps are the user's |
| Task 13 PCB | draft done | `pcb/README.md`: row spacing 25.4 mm ASSUMED, row side (J2 left) unverified; DRC/ERC 0; 7 jobs in `jobs/panel/` pass the checker; user must measure (9 items in the README) |
| Safety review of control/ | done, fixes applied and deployed (commit 68ea029) | open hardware questions added to `docs/HANDOFF-srm20.md` |

Extras beyond the plan: `maquina/cmd override` (feed/spindle during a job), alert-only vibration
threshold (`VIBRATION_ALERT_G`, off by default), orphan-job handling after a restart
("Liberar máquina"), `biblioteca/cmd borrar`, CI workflow proposal in `docs/propuestas/ci-tests.yml`
(not pushed as a workflow: the token lacks the `workflow` scope).

Pending: rerun `e2e_check.py` on the Pi after the Node-RED agent finishes (they share the simulator).
Local extra venv made by the PCB agent: `~/fresadora-pcb-venv` (pcbnew + shapely).

## Changes made on the Pi (to review / undo)

- `/etc/mosquitto/conf.d/fresadora.conf` + `/etc/mosquitto/fresadora.acl` (Ordenmoria keeps `#`); users `control`, `nodered`, `panel` added to `/etc/mosquitto/passwd` (backup `passwd.bak-fresadora`).
- MariaDB `iot08`: tables `fr_archivo`, `fr_trabajo`, `fr_evento`, `fr_lectura`; grants to `iot08@localhost`.
- System user/group `fresadora`; `ordenmoria` added to group `fresadora`; `/var/lib/fresadora/{trabajos,diario,subidas}`; `/etc/fresadora/`.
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
