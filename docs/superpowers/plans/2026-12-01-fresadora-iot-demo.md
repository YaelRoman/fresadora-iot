# Fresadora IoT demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A live demo where a phone dashboard arms a job on the Roland SRM-20, an ESP32 panel button starts it, and the Pi runs, supervises, pauses, cancels and logs it, with Z0 probing and a self-milled panel PCB as stretch goals.

**Architecture:** `fresadora-control` (Python, systemd on the Pi) is the only owner of the mill's USB device and runs a pure job state machine; Node-RED is the UI and the only MariaDB writer; the ESP32 panel and the services talk over Mosquitto. Hardware-free logic (state machine, G-code validation, probe search, panel logic) is unit-tested on a PC against the existing replay simulator; hardware steps are explicit checkpoints done by the user.

**Tech Stack:** Python 3.12+ (Pi: Debian 13, Python 3.13), `pyusb`, `paho-mqtt` 2.x, `matplotlib` (Agg), `gpiozero`, `unittest`; MicroPython + `umqtt.simple` on ESP32; Mosquitto; Node-RED 5 + Dashboard 2.0; MariaDB 11.8; KiCad 9 + existing `pcb2srm20.py`.

**Spec:** `docs/superpowers/specs/2026-11-30-fresadora-iot-design.md` (read it first; it holds the topic table, data model and state diagram this plan implements).

## Global Constraints

- Only commands confirmed in `docs/PROTOCOL.md` are ever sent to the mill. New ones used here: read work origin `0x3203` (6×i32) and set work origin `0x3336` (6×i32), both confirmed in captures `03-set-origin-*`.
- Wire format (checked in capture `03-set-origin-xy`): GET = control IN `bmRequestType 0xC1, bRequest 1, wValue = cmd, wIndex 0`; SET = control OUT `0x41, 1, wValue = cmd, wIndex 0`, data = `srm20.vendor_set_request(cmd, payload)` (i.e. `01 hi lo 00` + payload). Job data = raw file bytes on bulk OUT endpoint `0x01`. USB IDs: VID `0x0B75`, PID `0x039F`.
- Units: machine coordinates, int32, 0.001 mm. Travel X 0–203.2, Y 0–152.4, Z −60.5–0 mm.
- G-code accepted: only `G00 G01 G21 G90 G54 M03 M05 M30 F` words plus X/Y/Z values, ASCII, `( )` comments without `[ ] " '` inside; files are stored with CRLF.
- MQTT root `R = ibero/iot/alumno08/fresadora`; topics exactly as spec §5.5. Commands are never retained, carry a UUID `id`, receivers drop duplicate ids. Payloads are JSON with `"v": 1`.
- Job states (spec §5.2): `LISTO, ARMADO, CORTANDO, PAUSADO, FALLA`; arming expires after 60 s; panel counts as online only if its last `latido` is < 3 s old; resume needs the button again.
- Jobs start only from a panel button carrying the current `armado_id`. Never send `0x3004` (spindle) before a job; `M03` in the file starts the spindle.
- Python identifiers in English; MQTT fields, DB columns, UI text and state names in Spanish (as in the spec).
- No secrets in git: env files `chmod 600` on the Pi, `esp32/secrets.py` ignored, `*.example` files committed.
- Repo is public: nothing from `reference/` or `captures/` is committed.
- Tests: `cd control && python3 -m unittest discover -p 'test_*.py'` must pass after every task.

## Review Focus

1. **Bulk write stalls while the mill is paused** (cover open or our pause): writes time out repeatedly; this must be waiting, not `FALLA`. Test in Task 7 (`test_paused_machine_stalls_writes_without_failing`).
2. **Mill unplugged or powered off mid-job:** `OSError`/`USBError` → `FALLA`, job marked failed, service reconnects after re-enumeration and ~8 s homing, never resumes. Test in Task 7 (`test_usb_loss_marks_job_failed_and_reconnects`).
3. **Stale retained "en_linea" after the ESP32 died:** online must come from heartbeat age, not the retained status. Test in Task 5 (`test_retained_online_without_heartbeat_is_offline`).
4. **Double button press / QoS 1 redelivery:** one start only. Test in Task 5 (`test_duplicate_button_starts_once`).
5. **Uploaded file that fits the bed only from some origins:** checked at arm time against the current work origin. Test in Task 5 (`test_arm_refused_when_job_exceeds_travel_from_origin`).

---

## File structure

```
control/
  srm20.py            (modify) + work origin read/set
  usb_linux.py        (new)    PyUsbDevice transport + job writes
  sim.py              (new)    SimMachine moved out of tests, + job execution model
  fresadora/
    __init__.py
    gcode.py          validation, bounds, time estimate, preview PNG
    states.py         pure job state machine (no I/O)
    contract.py       topic names, payload builders, DuplicateFilter
    journal.py        jsonl event journal
    probe.py          Z0 search algorithm (stretch 1)
    service.py        wiring: device worker, job sender, MQTT bus, main()
  test_srm20.py       (modify) import SimMachine from sim
  test_usb_linux.py, test_gcode.py, test_states.py, test_service.py, test_probe.py
  tools/pi_spike.py   hardware checkpoint script
  deploy/             fresadora-control.service, 99-srm20.rules, control.env.example,
                      mosquitto/fresadora.conf, mosquitto/fresadora.acl
  requirements.txt
db/schema.sql
esp32/  boot.py, main.py, panel_logic.py, test_panel_logic.py, secrets.example.py, README.md
node-red/ flows.json, README.md
pcb/    panel KiCad project (stretch 2)
jobs/   air tests (+ panel PCB G-code in stretch 2)
```

---

### Task 1: Work origin in the library

**Files:**
- Modify: `control/srm20.py` (constants block, `Machine`)
- Modify: `control/test_srm20.py` (`SimMachine.vendor_set` replies for `0x3203`, store `0x3336`)

**Interfaces:**
- Produces: `CMD_READ_ORIGIN = 0x3203`, `CMD_SET_ORIGIN = 0x3336`; `Machine.work_origin() -> tuple[int, ...]` (6 ints); `Machine.set_origin(origin: tuple[int, ...]) -> None` (refuses unless `status().idle`, refuses values outside `limits()` for X/Y/Z, then sends and reads back, raising `SRM20Error` if the read-back differs); `Machine.origin_here(axes: str) -> tuple[int, ...]` where `axes` is `"xy"` or `"z"`: returns the new origin = current position on those axes, current work origin on the others (VPanel behaviour).

- [ ] **Step 1: Write failing tests** in `CommandTests`:
  - `test_set_origin_matches_capture`: sim position `(21340, 26130, -49820, 0, 0, 0)`, origin `(97090, 31130, -49820, 0, 0, 0)`; `machine.set_origin(machine.origin_here("xy"))` sends `(0x3336, bytes.fromhex("5c53000012660000643dffff" + "00" * 12))`.
  - `test_origin_here_z_keeps_xy`: origin `(1000, 2000, -100, 0,0,0)`, position `(5000, 6000, -40000, 0,0,0)` → `(1000, 2000, -40000, 0, 0, 0)`.
  - `test_set_origin_readback_mismatch_raises`: sim ignores the write → `SRM20Error`.
  - `test_set_origin_refused_when_not_idle`: state `0x983` → `SRM20Error`, no `0x3336` sent.
- [ ] **Step 2: Run** `python3 -m unittest test_srm20 -k origin` → FAIL (`AttributeError`).
- [ ] **Step 3: Implement** in `srm20.py` using `_ints(CMD_READ_ORIGIN, 6)` and `command(CMD_SET_ORIGIN, struct.pack(order + "6i", *origin))`. Add `origin xy|z` to the CLI (confirmation required, like `jog`).
- [ ] **Step 4: Run** all tests → PASS.
- [ ] **Step 5: Commit** `feat(control): read and set the work origin`.

### Task 2: Linux USB transport

**Files:**
- Create: `control/usb_linux.py`, `control/test_usb_linux.py`, `control/deploy/99-srm20.rules`, `control/requirements.txt`

**Interfaces:**
- Consumes: `srm20.vendor_set_request`, `srm20.SRM20Error`.
- Produces: `class PyUsbDevice` with `__init__(self, device=None)` (finds VID/PID when `None`, detaches the kernel driver from interface 0 if active, claims interface 0), `vendor_get(value: int, length: int) -> bytes`, `vendor_set(value: int, payload: bytes = b"") -> None`, `write_job(data: bytes, timeout_ms: int = 1000) -> int` (bytes accepted; returns the partial count on a USB timeout instead of raising), `device_id() -> str` (IEEE-1284 GET_DEVICE_ID class request `0xA1, 0, 0, 0, 1024`, skipping the 2-byte length prefix), `close()`, context manager. Other USB errors are re-raised as `OSError`.
- Constants: `VENDOR_ID = 0x0B75`, `PRODUCT_ID = 0x039F`, `BULK_OUT = 0x01`, `CONTROL_TIMEOUT_MS = 1000`.

- [ ] **Step 1: Write failing tests** with a fake `usb.core.Device` (a plain object recording `ctrl_transfer`/`write` calls; inject via `PyUsbDevice(device=fake)`):
  - `test_get_wire_format`: `vendor_get(0x0001, 8)` → `ctrl_transfer(0xC1, 1, 0x0001, 0, 8, 1000)`, returns `bytes`.
  - `test_set_wire_format_matches_capture`: `vendor_set(0x3203)` → `ctrl_transfer(0x41, 1, 0x3203, 0, bytes.fromhex("01320300"), 1000)`.
  - `test_write_job_returns_partial_on_timeout`: fake `write` raises `usb.core.USBTimeoutError` → returns 0; returns the length on success.
  - `test_other_usb_error_becomes_oserror`.
  - `test_machine_identify_through_pyusb`: `srm20.Machine(PyUsbDevice(device=fake))` with fake answering `01003412` → `machine.order == "<"`.
- [ ] **Step 2: Run** → FAIL (module missing). Locally: `python3 -m venv ~/fresadora-venv && ~/fresadora-venv/bin/pip install pyusb paho-mqtt matplotlib` and run tests with that interpreter from here on.
- [ ] **Step 3: Implement** `usb_linux.py`. `requirements.txt`: `pyusb>=1.2`, `paho-mqtt>=2.0`, `matplotlib`, `gpiozero` (Pi only). `99-srm20.rules`: `SUBSYSTEM=="usb", ATTR{idVendor}=="0b75", ATTR{idProduct}=="039f", MODE="0660", GROUP="fresadora"`.
- [ ] **Step 4: Run** all tests → PASS.
- [ ] **Step 5: Commit** `feat(control): pyusb transport for the Pi`.

### Task 3: Pi hardware spike (CHECKPOINT, user at the mill)

**Files:**
- Create: `control/tools/pi_spike.py`
- Modify: `docs/HANDOFF-srm20.md` (new section "Linux / Pi results")

**Interfaces:**
- Consumes: `PyUsbDevice`, `Machine` (Task 1, 2).
- Produces: confirmed facts the rest of the plan relies on, written into the handoff.

`pi_spike.py STEP` with steps, each printing what it will do and asking `y` before any motion: `id` (device ID + `identify` + `status().describe()` + `full_extended_status()`), `jog` (X +1 mm then −1 mm, via `plan_jog`), `origin` (read `0x3203`, write the same value back with `set_origin`, read again, print both), `air FILE` (refuse unless idle and cover closed; reset overrides to 100; write the file with `write_job` in 4096-byte chunks, printing state every 200 ms until `0x82`; on Ctrl+C call `machine.cancel()`), `pause-test FILE` (start the air test, pause after 5 s, resume after 5 s, cancel after 5 s more, printing state and time to effect).

- [ ] **Step 1:** Write the script; `python3 -m py_compile tools/pi_spike.py`.
- [ ] **Step 2 (user, Pi):** copy `control/` to the Pi, `sudo apt install python3-usb python3-paho-mqtt python3-matplotlib python3-gpiozero`, install the udev rule, `sudo groupadd -f fresadora && sudo usermod -aG fresadora $USER`, re-login. No tool fitted, nothing on the bed, VPanel not involved.
- [ ] **Step 3 (user):** run `id`. Expected: `MFG:Roland;CMD:RML-1;MDL:SRM-20;…`, state `0x82`. If `Resource busy`: kernel `usblp` holds it → the detach in `PyUsbDevice` must run; if still failing, `echo 'blacklist usblp' | sudo tee /etc/modprobe.d/no-usblp.conf`.
- [ ] **Step 4 (user):** `jog`, then `origin`. Expected: moves 1 mm and back; origin read-back equals the write.
- [ ] **Step 5 (user):** `air ../jobs/air-test.nc`, then `air ../jobs/air-test-spindle.nc`, then `pause-test ../jobs/air-test.nc`. Record: does `write_job` block until the machine consumes data (time per chunk)? Which spindle reading appears with `M03` (expected ≈ 8400 raw for 7000 rpm)? Pause/cancel latency.
- [ ] **Step 6:** write results into `docs/HANDOFF-srm20.md` "Linux / Pi results". **Gate:** if `id` or `air` cannot pass, stop and tell the user (fallback is the Windows bridge, spec §4).
- [ ] **Step 7: Commit** `test(control): Pi USB spike results`.

### Task 4: Reusable simulator with job execution

**Files:**
- Create: `control/sim.py`
- Modify: `control/test_srm20.py` (import `SimMachine`, `sim_machine` from `sim`; remove the local copies)

**Interfaces:**
- Produces: `class SimMachine` (existing behaviour unchanged, plus `vendor_set` replies for `0x3203` and storage for `0x3336` from Task 1) with new members: `write_job(data: bytes, timeout_ms: int = 1000) -> int`, `buffer_limit: int = 8192` (bytes held before writes return 0), `consume(n: int)` (machine "cuts" n bytes; called by `tick()`), `tick()` (advance one poll: consumes `consume_rate` bytes per tick unless paused or cover open; when the job's `M30` has been consumed, state goes `0x983 → 0x83 → 0x82` over two ticks), `open_cover()`, `close_cover()` (sets/clears `0x20000`; opening during a job adds `STATE_PAUSED`; `0x0271` refused with flag `0x10` while open), `unplug()` (every later call raises `OSError(5, "Access is denied")`), `replug()` (state `0x980` for `homing_ticks`, then `0x82`, origin preserved). `sim_machine(**kw) -> (SimMachine, Machine)` as today.

- [ ] **Step 1: Write failing tests** in `test_srm20.py` `SimTests`: `test_job_runs_to_idle` (write `air-test.nc` bytes, tick until `0x82`, saw `0x983` and `0x83`), `test_full_buffer_returns_zero`, `test_cover_pauses_and_refuses_resume`, `test_unplug_raises_oserror`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `sim.py` (state constants from `srm20`).
- [ ] **Step 4: Run** all tests → PASS (the 29 existing ones too).
- [ ] **Step 5: Commit** `refactor(control): reusable simulator with job model`.

### Task 5: G-code checks and the job state machine

**Files:**
- Create: `control/fresadora/__init__.py`, `control/fresadora/gcode.py`, `control/fresadora/states.py`, `control/test_gcode.py`, `control/test_states.py`

**Interfaces:**
- Produces (`gcode.py`):
  - `@dataclass(frozen=True) class Checked: ok: bool; reason: str; text: str (CRLF-normalised); min_mm: tuple[float,float,float]; max_mm: tuple[float,float,float]; seconds: float`
  - `check(data: bytes) -> Checked` — reasons (Spanish, shown in UI): `"no es ASCII"`, `"código no permitido: <word>"` (e.g. `S`, `G02`, `T1`, `M06`), `"comentario con [ ] o comillas"`, `"sin M30"`, `"archivo vacío"`. Bounds are work coordinates from G00/G01 moves. Time: feed moves at their `F` (mm/min), G00 at 1800 mm/min.
  - `fits(checked: Checked, origin: tuple[int,...], low: tuple[int,...], high: tuple[int,...]) -> bool` — origin + bounds inside limits for X, Y, Z (machine units).
  - `render_preview(text: str, png_path: Path) -> None` — matplotlib Agg; G01 solid, G00 dashed light; equal aspect.
- Produces (`states.py`):
  - `@dataclass class Conditions: machine_idle: bool; cover_closed: bool; panel_seen_at: float | None; overrides_ok: bool; file_fits: bool` and `panel_online(now) -> bool` (`panel_seen_at` within 3.0 s).
  - `class Job` with `state: str`, `job_id: int | None`, `armado_id: str | None`, `reason: str | None`, and methods that return `list[Action]`: `arm(job_id, cond, now)`, `button(armado_id, button_id, now)`, `pause(reason)`, `resume(cond, now)`, `cancel()`, `tick(cond, machine_state: int, all_bytes_sent: bool, now)`, `usb_lost()`, `usb_back()`, `interrupted_on_start(job_id)`.
  - `Action = tuple` kinds: `("start_sending",)`, `("machine_pause",)`, `("machine_resume",)`, `("machine_cancel",)`, `("panel", luz: str, buzzer: str | None, armado_id: str | None)`, `("event", tipo: str, severidad: str, detalle: dict)`, `("state_changed",)`. Light values: `verde`, `ambar`, `rojo`, `rojo_parpadeo`; buzzer values: `armado`, `fin`, `pausa`.
  - Rules from spec §5.2. Cover open while `CORTANDO` → `PAUSADO` reason `tapa` without `machine_pause` (the mill paused itself). Panel offline while `CORTANDO` → `machine_pause`, reason `panel`. `resume` only when cover closed and panel online → `ARMADO` with `resuming=True`; next valid button → `machine_resume`. Job ends when `all_bytes_sent` and machine back to `0x82` after the job bit was seen. Arming expiry 60 s and any condition lost while `ARMADO` → `LISTO` with an event.

- [ ] **Step 1: Write failing tests** (`test_gcode.py`): `test_air_test_is_valid` (`jobs/air-test.nc`: ok, `max_mm == (20, 20, 10)`, `25 <= seconds <= 45`), `test_rejects_s_word`, `test_rejects_arc`, `test_rejects_brackets_in_comment`, `test_requires_m30`, `test_lf_becomes_crlf`, `test_fits_checks_origin` (air test at origin X 190 mm → `False`), `test_preview_writes_png` (skip if matplotlib missing).
- [ ] **Step 2: Write failing tests** (`test_states.py`): `test_arm_requires_all_conditions` (each condition false → stays `LISTO`, event names the condition), `test_button_with_current_armado_starts`, `test_button_with_stale_armado_ignored`, `test_duplicate_button_starts_once` (same `button_id` twice), `test_arming_expires_after_60s`, `test_cover_open_pauses_without_command`, `test_panel_lost_pauses_machine`, `test_retained_online_without_heartbeat_is_offline` (`panel_seen_at=None` → arm refused), `test_resume_needs_closed_cover_and_button`, `test_job_ends_after_bytes_and_idle`, `test_cancel_from_pause`, `test_usb_lost_fails_job_and_back_returns_listo`, `test_interrupted_on_start`, `test_arm_refused_when_job_exceeds_travel_from_origin` (`file_fits=False`).
- [ ] **Step 3: Run** → FAIL.
- [ ] **Step 4: Implement** `gcode.py` and `states.py` (no I/O, `now` always passed in).
- [ ] **Step 5: Run** all tests → PASS.
- [ ] **Step 6: Commit** `feat(control): G-code checks and job state machine`.

### Task 6: MQTT contract helpers and journal

**Files:**
- Create: `control/fresadora/contract.py`, `control/fresadora/journal.py`, `control/test_contract.py`

**Interfaces:**
- Produces (`contract.py`): `ROOT = "ibero/iot/alumno08/fresadora"`, `topic(name: str) -> str` (e.g. `topic("trabajo/cmd")`); `DuplicateFilter(size: int = 256).seen(id: str) -> bool` (True if already seen; bounded memory); `machine_state_payload(status: Status, ext: ExtendedStatus | None) -> dict` (`v, palabra, flags, descripcion, posicion_mm[3], avance_mm_min, override_avance, override_husillo, tapa: "abierta"|"cerrada"`); `job_state_payload(job: Job, extra: dict) -> dict`; `event_payload(tipo, severidad, detalle, job_id) -> dict` (adds `id` = `uuid4`, `creado` ISO-8601 UTC).
- Produces (`journal.py`): `Journal(dir: Path)`, `.append(job_id: int, payload: dict)`, `.open_job() -> int | None` (last job with a start event and no end event), `.events(job_id) -> list[dict]`.

- [ ] **Step 1: Write failing tests**: `test_duplicate_filter`, `test_duplicate_filter_is_bounded`, `test_machine_payload_cover_flag`, `test_event_has_uuid`, `test_journal_finds_open_job` (tmp dir), `test_journal_closed_job_not_open`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** all → PASS.
- [ ] **Step 5: Commit** `feat(control): MQTT contract and local journal`.

### Task 7: The control service

**Files:**
- Create: `control/fresadora/service.py`, `control/test_service.py`, `control/deploy/fresadora-control.service`, `control/deploy/control.env.example`

**Interfaces:**
- Consumes: Tasks 1–6.
- Produces:
  - `class Bus(Protocol)`: `publish(topic: str, payload: dict | str, qos: int = 1, retain: bool = False)`, `subscribe(topic: str, handler: Callable[[str, dict], None])`. `PahoBus(host, port, user, password, client_id, will_topic)` (paho 2 `CallbackAPIVersion.VERSION2`, LWT `desconectado` retained on `R/servicio/control`, publishes `en_linea` retained on connect). `FakeBus` lives in the test.
  - `class ControlService(bus: Bus, open_device: Callable[[], Transport], library_dir: Path, journal: Journal, clock=time.monotonic, poll_s=0.2)` with `step()` (one poll: read status/extended, feed `Job.tick`, execute actions, push next job chunk, publish state on change and progress at 1 Hz) and `run_forever()`. One thread owns the device; MQTT handlers only enqueue. Command handling for `R/maquina/cmd` (`jog {eje, mm}`, `origen_xy`, `origen_z`, `ir_origen {ejes}`, `view`), `R/trabajo/cmd` (`armar {archivo_sha256}`, `pausar`, `reanudar`, `cancelar`, `reenviar_diario {trabajos: int = 5}` → republish every journal event of the last N jobs on `R/trabajo/evento`; allowed in any state), `R/biblioteca/cmd` (`validar {ruta, sha256}` → `gcode.check`, store `<sha256>.nc` + `.png`, reply on `R/biblioteca/evento`), `R/panel/latido` and `R/panel/boton`. Machine commands only in `LISTO` with the machine idle; otherwise an event `rechazado` with the reason.
  - Before `start_sending`: set feed and spindle override to 100.
  - Job sending: chunks of 4096 bytes via `write_job`; a return of 0 is "machine busy", never an error.
  - Device loss: any `OSError` → `Job.usb_lost()`, close, retry `open_device` every 2 s; after it opens, wait for `idle` then `Job.usb_back()`.
  - `main()`: reads env `MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASS, LIBRARY_DIR=/var/lib/fresadora/trabajos, JOURNAL_DIR=/var/lib/fresadora/diario, PROBE_GPIO, PROBE_OFFSET_MM=0.08`; on start, `journal.open_job()` → `Job.interrupted_on_start`.
  - Unit: `User=fresadora`, `SupplementaryGroups=fresadora gpio`, `WorkingDirectory=/var/lib/fresadora`, `EnvironmentFile=/etc/fresadora/control.env`, `ExecStart=/usr/bin/python3 -m fresadora.service`, `Restart=on-failure`, `After=mosquitto.service`.

- [ ] **Step 1: Write failing integration tests** with `FakeBus` + `SimMachine` + fake clock, calling `step()` and `sim.tick()` in a loop:
  - `test_full_air_job` (validate air test → arm → latido → button → runs → `LISTO`; events `iniciado`, `terminado`; journal closed).
  - `test_overrides_reset_before_job` (sim overrides 200/16 → `0x0258`=100 and `0x3006`=100 sent before the first `write_job`).
  - `test_paused_machine_stalls_writes_without_failing` (open cover mid-job for 50 steps → state `PAUSADO`, never `FALLA`; close, resume + button → finishes).
  - `test_panel_heartbeat_loss_pauses` (stop latido for >3 s of fake clock → `0x0270` sent).
  - `test_duplicate_command_id_applied_once` (`pausar` twice with same `id` → one `0x0270`).
  - `test_usb_loss_marks_job_failed_and_reconnects` (`sim.unplug()` mid-job → `FALLA` event; `replug()` → after homing, `LISTO`; no `write_job` after replug).
  - `test_jog_refused_while_cutting`.
  - `test_restart_with_open_job_marks_interrupted`.
  - `test_reenviar_diario_republishes_same_ids` (after a job, `reenviar_diario` publishes the journal events again with their original `id`s).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** all → PASS.
- [ ] **Step 5: Commit** `feat(control): fresadora-control service`.

### Task 8: Broker accounts and database (user on the Pi)

**Files:**
- Create: `control/deploy/mosquitto/fresadora.conf`, `control/deploy/mosquitto/fresadora.acl`, `db/schema.sql`, `db/README.md`

**Interfaces:**
- Produces: MQTT users `control`, `nodered`, `panel` (passwords chosen on the Pi, never committed); ACL: `control` readwrite `R/#`; `panel` write `R/panel/estado`, `R/panel/latido`, `R/panel/boton`, `R/panel/vibracion`, read `R/panel/cmd`; `nodered` read `R/#`, write `R/maquina/cmd`, `R/trabajo/cmd`, `R/biblioteca/cmd`. Existing `Ordenmoria` user and P3 topics stay untouched.
- Tables exactly as spec §5.6 (`fr_archivo`, `fr_trabajo`, `fr_evento`, `fr_lectura`), InnoDB, utf8mb4, `fr_evento.id CHAR(36) PRIMARY KEY`; grants to the existing DML user `iot08@localhost`.

- [ ] **Step 1:** Write the files; check SQL locally if MariaDB/sqlite is not available by review only (no local DB).
- [ ] **Step 2 (user):** `sudo mosquitto_passwd /etc/mosquitto/passwd control` (and `nodered`, `panel`), include the conf, `sudo systemctl restart mosquitto`. Verify: `mosquitto_pub -u panel -P … -t ibero/iot/alumno08/fresadora/trabajo/cmd -m x` is dropped (check with a `control` subscriber) while `…/panel/latido` arrives.
- [ ] **Step 3 (user):** `sudo mariadb iot08 < db/schema.sql`; `SHOW TABLES LIKE 'fr_%';` → 4 tables.
- [ ] **Step 4 (user):** install the service: `sudo useradd -r -g fresadora fresadora`, `/var/lib/fresadora/{trabajos,diario}` owned by it, `/etc/fresadora/control.env` `chmod 600`, copy `control/` to `/opt/fresadora`, `systemctl enable --now fresadora-control`. Verify: `mosquitto_sub -u nodered … -t 'ibero/iot/alumno08/fresadora/#' -v` shows `servicio/control en_linea` and `maquina/estado`.
- [ ] **Step 5: Commit** `feat: broker ACL, schema and service deployment`.

### Task 9: ESP32 panel

**Files:**
- Create: `esp32/panel_logic.py`, `esp32/test_panel_logic.py`, `esp32/main.py`, `esp32/boot.py`, `esp32/secrets.example.py`, `esp32/README.md`

**Interfaces:**
- Consumes: topics `R/panel/*` (spec §5.5).
- Produces: pins (avoid strapping pins 0, 2, 5, 12, 15): button GPIO26 (pull-up, to GND), LEDs green GPIO16, amber GPIO17, red GPIO18 (330 Ω each), buzzer GPIO19 PWM → 1 kΩ → NPN base (2N2222/BC547), buzzer between 3V3 and collector; MPU-6050 SDA GPIO21, SCL GPIO22, address `0x68`.
- `panel_logic.py` (pure Python, runs under CPython and MicroPython): `Debouncer(ms=30).update(level: int, now_ms: int) -> bool` (True once per press), `light_pattern(luz: str, now_ms: int, broker_ok: bool) -> tuple[int,int,int]` (G, A, R; `rojo_parpadeo` 2 Hz, no broker → amber 1 Hz blink), `VibrationWindow().add(ax, ay, az)` and `.result() -> tuple[float, float]` (RMS and peak of `|a| − 1 g` in g, then reset), `BUZZ = {"armado": [(2000, 100)], "fin": [(1500, 150), (2000, 150)], "pausa": [(800, 400)]}` (Hz, ms).
- `main.py`: Wi-Fi + `umqtt.simple` with LWT `desconectado` retained on `R/panel/estado`, publish `en_linea` on connect, `latido {v, seq, uptime_ms}` each 1 s, `vibracion {v, seq, rms_g, pico_g}` each 1 s (MPU at ~200 Hz sampling in the loop; FIFO not required at this rate), button → `boton {v, id: "b-<seq>", armado_id}` with the last `armado_id` from `R/panel/cmd`, reconnect with backoff, `check_msg()` non-blocking.

- [ ] **Step 1: Write failing tests** (`python3 -m unittest esp32/test_panel_logic.py`): `test_debounce_single_press`, `test_blink_patterns`, `test_no_broker_blinks_amber`, `test_vibration_at_rest_is_near_zero`, `test_vibration_peak`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** `panel_logic.py`, then `main.py`. **Step 4: Run** → PASS.
- [ ] **Step 5 (user, breadboard):** flash MicroPython, copy files with `mpremote`, create `secrets.py`. Verify with `mosquitto_sub`: `latido` each second, `vibracion` rising when tapping the MPU, LWT `desconectado` within the keepalive after unplugging; `mosquitto_pub -t …/panel/cmd -m '{"v":1,"id":"t1","luz":"ambar","buzzer":"armado","armado_id":"a1"}'` lights amber and beeps; pressing the button publishes `armado_id: "a1"`.
- [ ] **Step 6: Commit** `feat(esp32): operator panel firmware`.

### Task 10: Node-RED flows and dashboard (user on the Pi, Claude drafts)

**Files:**
- Create: `node-red/flows.json`, `node-red/README.md`

**Interfaces:**
- Consumes: MQTT contract (user `nodered`), tables from Task 8, library files written by control in `/var/lib/fresadora/trabajos` (Node-RED user needs read access: add it to group `fresadora`).
- Produces: Dashboard 2.0 pages from spec §5.4 — **Biblioteca** (table from `fr_archivo`, preview image served by an `http in` GET `/fresadora/preview/:sha` that reads `<sha>.png`, upload via `http in` POST `/fresadora/subir` multipart: save to a temp path, compute sha256, publish `biblioteca/cmd validar`; on `biblioteca/evento` insert `fr_archivo`; button "Armar"), **Máquina** (status from retained `maquina/estado`; jog buttons for X/Y/Z with steps 0.1/1/10 mm behind a confirm dialog; "Fijar origen XY", "Fijar origen Z", "Ir a origen XY/Z", "Vista"), **Trabajo** (state, approximate progress, pause/resume/cancel, vibration line chart), **Historial** (last 50 `fr_trabajo` with events). DB writer subscribes to `trabajo/evento` (insert `fr_evento`, `INSERT IGNORE` by id; update `fr_trabajo` on `iniciado/terminado/cancelado/falla/interrumpido`) and to `panel/vibracion` (insert `fr_lectura` with the current `trabajo_id` or NULL). Every command gets `id = uuid`. On Node-RED start (inject once, 5 s delay) publish `trabajo/cmd reenviar_diario` so events missed while it was down are inserted (duplicates ignored by `INSERT IGNORE`). `settings.js`: `httpNodeAuth` with a bcrypt user so `/dashboard` and `/fresadora/*` need login.

- [ ] **Step 1:** Claude drafts the flow functions (UUID, payload builders, SQL with parameters) and the README with import steps.
- [ ] **Step 2 (user):** import, wire the MQTT and MariaDB config nodes (credentials stay in Node-RED's encrypted credentials file), deploy.
- [ ] **Step 3 (user, with service running against the real mill or `--sim`):** from the phone on `IoT-08`: upload `jobs/air-test.nc` → appears with preview and ~35 s estimate; upload a file with `S7000` → rejected with `código no permitido: S7000`; jog 1 mm (confirm dialog shown); history lists the upload.
- [ ] **Step 4:** export flows without credentials to `node-red/flows.json`; `grep -i pass node-red/flows.json` returns nothing secret.
- [ ] **Step 5: Commit** `feat(node-red): dashboard, upload and history`.

`service.py` must support `python3 -m fresadora.service --sim` (uses `SimMachine` with a background `tick()` thread) so Task 10 can proceed before or without the mill.

### Task 11: Integration on the mill (CHECKPOINT, demo rehearsal)

**Files:**
- Create: `docs/demo-checklist.md` (Spanish; demo script from spec §7 with a result column)

- [ ] **Step 1:** write the checklist.
- [ ] **Step 2 (user):** run it twice with `air-test-spindle.nc`, no tool fitted the first time: arm (amber + beep) → button (red) → progress → open cover (pause, alert, event) → close → resume + button → unplug ESP32 (pause within 3 s) → plug back → resume + button → cancel → history shows all events. Also: stop Node-RED mid-job (job continues; after it restarts, `reenviar_diario` fills the missing events into history); `systemctl restart fresadora-control` mid-job → job marked `interrumpido`, machine paused or cancelled by the user from the dashboard.
- [ ] **Step 3:** fix what failed (each fix: failing test first in the owning module), re-run.
- [ ] **Step 4:** update `docs/ARQUITECTURA.md` §0 with what is demonstrated and the README status.
- [ ] **Step 5: Commit** `docs: demo checklist and results`.

### Task 12 (Stretch 1): Z0 probe

**Files:**
- Create: `control/fresadora/probe.py`, `control/test_probe.py`
- Modify: `control/fresadora/service.py` (`R/maquina/cmd` `sondear`), `node-red/flows.json` (button on Máquina page)

**Interfaces:**
- Produces: `find_surface(move_z: Callable[[int], None], z_now: Callable[[], int], touching: Callable[[], bool], coarse=100, fine=10, back_off=200, max_travel=3000) -> int` (machine units; raises `ProbeError` on no contact within `max_travel`, or when already touching at start; lifts `back_off` before raising). Service: in `LISTO` only, spindle never commanded, `z0 = find_surface(...) + round(PROBE_OFFSET_MM * 1000)`, `set_origin(origin with Z = z0)`, event `z0_medido {z0_mm, offset_mm}`; `gpiozero.Button(PROBE_GPIO, pull_up=True)` = touching when pressed.

- [ ] **Step 1: Write failing tests** with a fake Z axis and a surface at −12 345: `test_finds_surface_within_fine_step` (result in −12 350..−12 340), `test_no_contact_raises_and_lifts`, `test_already_touching_raises`, `test_never_moves_more_than_coarse_per_step`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** all → PASS.
- [ ] **Step 5 (user):** multimeter: collet/bit to frame and to Pi GND; decide where the GND clip goes (spec §5.1). Bench: touch the clips by hand while `sondear` runs 10 mm above the bed → stops at the first touch. Then on copper with the V-bit; compare with the paper method on the same spot and adjust `PROBE_OFFSET_MM`.
- [ ] **Step 6: Commit** `feat(control): Z0 probing`.

### Task 13 (Stretch 2): Panel PCB

**Files:**
- Create: `pcb/panel/` (KiCad 9 project), `jobs/panel/*.nc` + `preview.png`, `pcb/README.md`

**Interfaces:**
- Consumes: Task 9 pin map; `reference/pcb_process/scripts/srm20/pcb2srm20.py` (run from its local copy; not committed).
- Produces: single-layer board, copper on `B.Cu`, tracks ≥ 0.5 mm, clearance ≥ 0.4 mm, THT pads ≈ drill + 0.9 mm, no vias; 2×19 female headers for the DevKit at the **caliper-measured** row spacing; GY-521 8-pin header; 3 LEDs + 330 Ω; NPN + 1 kΩ + buzzer; 2-pin terminal for the panel button; mounting holes.

- [ ] **Step 1 (user):** caliper: DevKit row spacing and pin-1 position, buzzer pin pitch, GY-521 header position.
- [ ] **Step 2:** design the board (schematic + layout), run DRC with the rules above: 0 errors.
- [ ] **Step 3:** generate G-code with `pcb2srm20.py` into `jobs/panel/`; `gcode.check` each file → ok; view `preview.png`.
- [ ] **Step 4 (user):** upload and mill through the dashboard (probe if Task 12 is done, paper method otherwise).
- [ ] **Step 5: Commit** `feat(pcb): ESP32 panel board`.

---

## Order and owners

Day 1: Task 1 → 2 → **3 (user, gate)** in parallel with 4 → 5 → 6 → 7 (Claude); Task 8 and 9 hardware steps (user) while 7 is built. Day 2: 10 → **11** → 12 → 13. Task 13 Steps 1–3 can start any time after Task 9's pin map.
