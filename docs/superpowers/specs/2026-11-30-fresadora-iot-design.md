# Fresadora IoT: demo design

Date: 2026-11-30. Demo: live, in two days (2026-12-02, to confirm).
Status: approved decisions from the brainstorm of 2026-11-30. Supersedes the scope of
`docs/ARQUITECTURA.md` v0.1 where they differ; that document gets updated to v0.2 (Spanish,
professor-facing) from this one.

## 1. Intent

IoT course project (Ibero, Otoño 2026). Turn the Roland SRM-20 desktop mill into a connected,
Bambu-style machine on the local network, replacing VPanel. The course requires Raspberry Pi,
MQTT, Node-RED, MariaDB and ESP32. Success = a **live demo** where the whole loop works every
time: pick a job on the phone, arm it, start it with a physical button at the machine, watch it,
pause/resume/cancel it, see the cover and a lost panel stop it, and see it all in the history.

The USB protocol is already reverse engineered and implemented (`srm20.py`, verified on the real
machine from Windows). See `docs/PROTOCOL.md` and `docs/HANDOFF-srm20.md`. Build on it; do not redo it.

## 2. Goals, non-goals, anti-goals

**Core (must work at the demo)**

1. Mill control runs **natively on the Pi** over USB (`pyusb`), no Windows PC.
2. Dashboard on the phone: job library with previews, `.nc` upload, machine setup (jog, set
   XY/Z origin, go to origin, view), arm, pause/resume/cancel, live status, alerts, history.
3. ESP32 panel at the machine: start/resume button, 3-LED light, passive buzzer, MPU-6050
   vibration (RMS/peak each second), heartbeat + LWT.
4. Cover open pauses the job, read from the **mill's own status flag** (bit `0x20000`).
5. Losing the panel (LWT or heartbeat timeout) pauses a running job and blocks arming.
6. History in MariaDB: jobs, events, vibration readings.
7. Demo job: `air-test.nc` / `air-test-spindle.nc` (cut 10 mm above the origin).

**Stretch, in this order**

1. **Z0 probing** with the Pi GPIO (contact between bit and copper), configurable offset.
2. **Panel PCB**: single-layer board for the ESP32 panel, designed in KiCad, G-code from the
   existing `pcb2srm20.py`, milled live through this system as the real demo job.

**Non-goals (stay in the architecture document as next phase)**

KiCad upload and G-code generation on the Pi, guided multi-tool wizard, extraction relay,
reed switch (dropped: the mill reports the cover), OLED, internet/cloud access, multi-layer boards.

**Anti-goals (a failure even if it "works")**

- Motion or spindle start from a single network request. Jobs start only with the physical button
  for the current arming; manual jogs need an explicit confirmation in the UI.
- Sending any command not marked confirmed in `PROTOCOL.md` (unknown commands such as `0x0281`
  can overwrite calibration).
- A running cut that depends on Node-RED, MariaDB, the phone or Wi-Fi to keep going.
- Treating MQTT or the dashboard as an emergency stop. The mill's cover and physical controls are
  the protection.

## 3. Constraints

- Hardware: Raspberry Pi 5 (`pi-iot-08`, Debian 13, AP `IoT-08` on `wlan1`, 192.168.100.113/28)
  with Mosquitto, Node-RED 5 + Dashboard 2.0, MariaDB 11.8 (`iot08`) already running from Práctica 3.
  ESP32 DevKit 38-pin, push button, LEDs, passive buzzer, MPU-6050 (GY-521). No OLED.
- Mill facts (from `HANDOFF-srm20.md`): exclusive USB access; status block lags one read; units
  0.001 mm machine coordinates; travel X 0–203.2, Y 0–152.4, Z −60.5–0; power-cycle re-enumerates
  and homes for ~8 s; overrides persist after a job; no progress counter; job end is
  `0x983 → 0x83 → 0x82`.
- Job data is the raw `.nc` text on bulk OUT endpoint `0x01` (checked in capture `05`: 252 bytes,
  identical to `air-test.nc`, no header). The Windows print queue adds nothing.
- G-code rules: only `G00 G01 G21 G90 G54 M03 M05 M30 F`, ASCII, CRLF, `( )` comments without
  brackets or quotes.
- Public GitHub repo. No secrets, no Roland material, no third-party team files in it.
- Two days, one person plus Claude.

## 4. Approaches considered for the mill host

| | Approach | Trade-off |
|---|---|---|
| A | **Native on the Pi with `pyusb`** (chosen) | Matches the architecture, one box, probe and motion in one process. Untested on Linux: the `usblp` kernel driver may claim the device (detach it or a udev rule). |
| B | Windows bridge: `srm20.py` on the laptop + MQTT client | Works today, but the laptop must stay at the mill on the AP, probing crosses the network, weaker "Pi is the gateway" story. |
| C | Time-boxed A, fall back to B | Recommended by Claude; the user chose A. |

**Decision: A.** The Windows transport stays in the code, so B remains possible if the spike fails.
The first hardware step is the Pi spike, in risk order: device ID + status → 1 mm jog → `air-test.nc`.

## 5. System

```
Phone/laptop --HTTP--> Node-RED (Dashboard 2.0, upload, orchestration, DB writer) --SQL--> MariaDB
                            |  MQTT (Mosquitto, auth + ACL)
          +-----------------+------------------+
   fresadora-control (Python, systemd)     ESP32 panel (MicroPython, Wi-Fi)
     - sole USB owner (pyusb)                 - button, 3 LEDs, buzzer, MPU-6050
     - job state machine + interlocks         - heartbeat, LWT
     - library validation + previews
     - probe on Pi GPIO (stretch)
          | USB
       Roland SRM-20
```

### 5.1 `fresadora-control` (Pi, Python, systemd)

Grows out of `srm20.py` into a package under `control/`.

- **Transports** behind the existing `Transport` protocol: `PyUsbDevice` (new, Linux: control
  requests `0xC1/0x41`, bRequest 1, wValue = command; job bytes via bulk OUT `0x01`),
  `UsbPrintDevice` (existing, Windows), and the simulator from `test_srm20.py` promoted to a
  reusable module so services run without the mill.
- **Machine logic**: `Machine` class unchanged in behaviour; keep `require_idle`, limit checks and
  the "status lags one read" handling. Add `set_origin()` for `0x3336` (decoded from capture
  `03-set-origin-*`, never sent by our code: first test is read `0x3203`, write the same value back,
  read again).
- **Poller**: one thread owns the device; status ~5 Hz; publishes `R/maquina/estado` (retained) on
  change and `R/trabajo/progreso` at 1 Hz while a job runs. Commands from MQTT go through a queue
  into that thread so USB access is serialised.
- **Job sender**: writes the file in chunks (e.g. 4 KB) with a timeout per write so a cancel can
  stop it between chunks. Pause/resume/cancel are control requests sent while the bulk write is
  pending. Cancel follows VPanel's sequence: `0x0270`, `0x0272`, then `0x0271` once state shows
  `0x4000`.
- **Before each job**: reset feed and spindle overrides to 100 %, check state `0x82`, cover closed.
  Spindle: jobs carry `M03`/`M05`; `0x3004` turns the spindle on immediately, so do **not** send it
  before a job. Verify with `air-test-spindle.nc` which RPM `M03` uses (expected: 7000 max). [verify]
- **Progress**: estimated time from the G-code (feeds, rapids at 1800 mm/min) blended with the share
  of bytes accepted by the endpoint; reported as approximate.
- **Library**: files in `/var/lib/fresadora/trabajos/<sha256>.nc` plus `<sha256>.png` preview.
  On an upload request, control validates (allowed codes only, ASCII, CRLF normalised, coordinates
  within travel once offset by the current origin is known at arm time), estimates time, renders
  the toolpath preview (matplotlib), and replies with the result.
- **Local journal**: `/var/lib/fresadora/diario/<trabajo_id>.jsonl`, every event with a UUID,
  so nothing is lost if Node-RED or MariaDB are down.
- **Probe (stretch 1)**: GPIO input with pull-up through 1 kΩ to a clip on the copper; GND clip on
  the bit shank. Spindle off. From ~2 mm above: 0.1 mm steps (jog `0x0262`, wait idle, read pin),
  on contact back off 0.2 mm, repeat with 0.01 mm steps, then write Z origin via `0x3336` keeping
  X/Y from `0x3203`, applying `probe_offset_mm` (start +0.08 mm, because the existing G-code depths
  were tuned with the paper method). Abort and lift after 3 mm of travel without contact.
  Before first use: measure with a multimeter whether the collet is tied to frame/USB ground.

### 5.2 Job state machine (control)

```
LISTO --arm (preconditions ok)--> ARMADO --button with current armado_id--> CORTANDO
ARMADO --timeout 60 s or condition lost--> LISTO
CORTANDO --pause cmd | cover open | panel lost--> PAUSADO
PAUSADO --resume cmd (arms again) + button--> CORTANDO
CORTANDO --machine back to 0x82 after all bytes sent--> TERMINADO --> LISTO
CORTANDO/PAUSADO --cancel--> CANCELADO --> LISTO
any --USB error / machine gone--> FALLA (no automatic retry; reopen with find + wait for 0x82)
```

Arming preconditions: machine `0x82` and no refused flag, cover closed, panel online (heartbeat
< 3 s old), file validated with matching hash, overrides at 100 %, no other active job.
On control restart with an open job in the journal: mark it interrupted, never resume.

Resume after a cover pause: the machine refuses resume until the cover closes (flag `0x10`); control
only offers resume when the cover flag is clear.

### 5.3 ESP32 panel (MicroPython, `umqtt.simple`)

| Element | Part | Notes |
|---|---|---|
| Start/resume button | Push button, internal pull-up | Debounced; publishes with the last `armado_id` it received |
| Light | Green, amber, red LEDs + resistors | Colours per `ARQUITECTURA.md` 5.4; blinking amber = no broker |
| Buzzer | Passive, PWM through NPN transistor + base resistor | Beep on arm, pass end, pause |
| Vibration | MPU-6050 (GY-521), I2C | RMS and peak per 1 s window; alert-only threshold (uncalibrated, never auto-pauses) |

Pins avoid ESP32 strapping pins; exact assignment is the builder's call, recorded in `esp32/README.md`.
Secrets in `secrets.py`, gitignored, with a `secrets.example.py`.

### 5.4 Node-RED

- Dashboard 2.0 pages: **Biblioteca** (list, preview, upload, arm), **Máquina** (status, position,
  jog with step sizes 0.1/1/10 mm and confirmation, set XY origin, set Z origin, go to origin,
  view; probe button when stretch 1 lands), **Trabajo** (state, progress, pause/resume/cancel,
  vibration chart), **Historial** (jobs and events from MariaDB).
- The only writer to MariaDB, parameterised queries.
- Turns UI actions into MQTT commands with an `id` (UUID); never decides safety.
- Dashboard protected with `httpNodeAuth`; editor keeps `adminAuth`.

Machine setup (jog, origin) is **core**, not optional: VPanel cannot run while our service owns the
mill, so the dashboard must cover everything needed to prepare a job.

### 5.5 MQTT contract (root `R = ibero/iot/alumno08/fresadora`)

| Topic | Pub | Sub | QoS | Ret. | Content |
|---|---|---|:-:|:-:|---|
| `R/servicio/control` | control | NR | 1 | yes | `en_linea` / `desconectado` (LWT) |
| `R/panel/estado` | ESP32 | control, NR | 1 | yes | `en_linea` / `desconectado` (LWT) |
| `R/panel/latido` | ESP32 | control | 0 | no | `{seq, uptime_ms}` each 1 s |
| `R/panel/boton` | ESP32 | control | 1 | no | `{id, armado_id}` |
| `R/panel/vibracion` | ESP32 | control, NR | 0 | no | `{seq, rms_g, pico_g}` each 1 s |
| `R/panel/cmd` | control | ESP32 | 1 | no | `{luz, buzzer, armado_id}` |
| `R/maquina/estado` | control | NR | 1 | yes | state word, flags, position, feed, overrides, cover |
| `R/maquina/cmd` | NR | control | 1 | no | `jog`, `origen_xy`, `origen_z`, `ir_origen`, `view`, `sondear` |
| `R/biblioteca/cmd` | NR | control | 1 | no | `validar` (path + sha256) |
| `R/biblioteca/evento` | control | NR | 1 | no | validated / rejected + reason, estimate, preview path |
| `R/trabajo/cmd` | NR | control | 1 | no | `armar`, `pausar`, `reanudar`, `cancelar` |
| `R/trabajo/estado` | control | NR | 1 | yes | full current job state |
| `R/trabajo/progreso` | control | NR | 0 | no | fraction, elapsed, position |
| `R/trabajo/evento` | control | NR | 1 | no | event with UUID |

Rules: commands are never retained; every command has an `id` and receivers drop duplicates;
one MQTT user per client (`control`, `nodered`, `panel`) with an ACL; passwords in `chmod 600`
env files on the Pi, never in the repo.

### 5.6 Data (MariaDB `iot08`, prefix `fr_`)

- `fr_archivo(id, nombre, sha256 UNIQUE, bytes, segundos_estimados, creado)`
- `fr_trabajo(id, archivo_id FK, estado, z0_metodo, inicio, fin, motivo)`
- `fr_evento(id CHAR(36) PK, trabajo_id FK NULL, tipo, severidad, detalle JSON, creado)`; the UUID
  key makes journal replays idempotent.
- `fr_lectura(id, trabajo_id FK NULL, rms_g, pico_g, creado)`

## 6. Repository

Public GitHub repo `fresadora-iot` (name is Claude's default; user may rename). Layout:

```
Proyecto/
  README.md
  .gitignore
  docs/        ARQUITECTURA.md, PROTOCOL.md, HANDOFF-srm20.md, superpowers/specs|plans/
  control/     srm20 library, service, simulator, tests, tools/   (from srm20-control/)
  esp32/       panel firmware
  node-red/    flows
  db/          schema.sql
  jobs/        seed library: air-test.nc, air-test-spindle.nc
  pcb/         panel board (stretch 2)
  propuesta/   proposal and figures (tracked)
  spikes/      vpanel_re scripts and findings (tracked; no Roland binaries or disassembly)
  reference/   NOT tracked (third-party team material, Roland manual)
  captures/    NOT tracked (USBPcap records the whole hub; capture 04 holds a team board's G-code)
```

Also ignored: `.env`, `*.env`, `secrets.py`, venvs, `__pycache__`, KiCad backups.
`ARQUITECTURA.md` links into `reference/` remain local-only references.

## 7. Plan shape and demo script

Order (each step usable on its own):

1. Restructure + repo (tonight).
2. Pi USB spike: ID/status → jog → air test. Set-origin read/write-back test.
3. Control service against the simulator: state machine, MQTT, journal, library validation.
4. DB schema + Node-RED flows + dashboard.
5. ESP32 panel on breadboard.
6. Integration on the real mill with air tests: arm/button, pause/resume, cancel, cover, panel loss.
7. Stretch 1: probe. 8. Stretch 2: panel PCB (design can run in parallel from step 2).

Demo script: upload/select job → set origin from the dashboard → arm (amber + beep) → press button
(red) → watch progress and vibration → open cover (pause, alert) → close + resume with button →
unplug ESP32 (pause) → cancel → show history. Stretch: probe Z0, then mill the panel PCB.

Key tests: duplicate command `id` applied once; button without/with stale `armado_id` does nothing;
panel loss during a simulated job pauses within 3 s; Node-RED stopped mid-job → job continues and
history fills in later; control restart with an open job → marked interrupted; invalid `.nc`
rejected with a reason.

## 8. Left to the builder

- ESP32 pin assignment; panel PCB layout (needs the caliper-measured row spacing of the 38-pin
  DevKit before drawing the footprint).
- Chunk size and timeouts for bulk writes; poller rate tuning.
- How the dashboard uploads files (Dashboard 2.0 file input or an `http in` endpoint).
- Preview rendering details; time-estimate formula refinements.
- Vibration alert threshold (start from a first air-test baseline).

## 9. Open items to verify on hardware

- `usblp` vs `pyusb` claim on the Pi; whether bulk writes block until the machine consumes data.
- `0x3336` set origin from our code.
- Which RPM `M03` uses without VPanel; pause/cancel latency vs the machine's buffer.
- Collet/bit ground continuity before probing.
