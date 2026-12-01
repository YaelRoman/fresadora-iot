# Autonomous run log (2026-12-01, ~01:00 to ~11:30)

Working branch: `demo-impl` (pushed to origin). Mill NOT connected: everything runs against the simulator.
Local venv: `~/fresadora-venv` (pyusb, paho-mqtt, matplotlib, mpremote, esptool, pymysql).
Pi: `ssh pi-iot` (key `~/.ssh/id_ed25519_pi_claude`, temporary NOPASSWD sudo in `/etc/sudoers.d/90-claude-temp`).
Secrets on the Pi: `/etc/fresadora/credenciales.env` (root, 600): MQTT passwords for `control`, `nodered`, `panel`, dashboard user/password.

## State

| Item | State | Notes |
|---|---|---|
| Task 1 work origin | pending | |
| Task 2 pyusb transport | pending | |
| Task 3 pi_spike.py | pending | script only; hardware steps are the user's |
| Task 4 simulator | pending | |
| Task 5 gcode + states | pending | |
| Task 6 contract + journal | pending | |
| Task 7 service | pending | |
| Task 8 broker/DB | infra done on Pi 01:15 | users+ACL verified, 4 fr_ tables, user/group `fresadora`, dirs in /var/lib/fresadora; service deploy pending Task 7 |
| Task 9 ESP32 | background agent running | |
| Task 10 Node-RED | pending | |
| Task 11 checklist | pending | |
| Task 12 probe | pending | |
| Task 13 PCB | pending | |

## Changes made on the Pi (to review / undo)

- `/etc/mosquitto/conf.d/fresadora.conf` + `/etc/mosquitto/fresadora.acl` (Ordenmoria keeps `#`); users `control`, `nodered`, `panel` added to `/etc/mosquitto/passwd` (backup `passwd.bak-fresadora`).
- MariaDB `iot08`: tables `fr_archivo`, `fr_trabajo`, `fr_evento`, `fr_lectura`; grants to `iot08@localhost`.
- System user/group `fresadora`; `ordenmoria` added to group `fresadora`; `/var/lib/fresadora/{trabajos,diario,subidas}`; `/etc/fresadora/`.
- apt: Debian package lists were empty (0-byte files); removed and re-fetched. Installed `python3-usb`, `python3-matplotlib`.

## Pendiente del usuario

- Remove `/etc/sudoers.d/90-claude-temp` and the `claude-temp-pi` line in the Pi's `~/.ssh/authorized_keys` when done.
- Task 3 hardware spike on the real mill (steps 2-6), Task 11 rehearsal, Task 12 step 5, Task 13 steps 1 and 4.

## Decisions / deviations

- `fr_trabajo.id` is assigned by control (journal is the source of truth), not AUTO_INCREMENT.
- `fr_archivo` has extra columns `ancho_mm`, `alto_mm`, `z_min_mm` for the library UI.
