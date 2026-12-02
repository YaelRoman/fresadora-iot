# Handoff: Roland SRM-20 control layer for the IoT project

Written 2026-11-30 for the agent planning the IoT project. Read this first,
then `PROTOCOL.md` for byte-level detail.

## Goal and current state

The user wants to control and monitor a Roland SRM-20 desktop mill from their
own software instead of Roland's VPanel. The USB protocol was reverse
engineered (static analysis of `SRM20ControlAPI.dll` plus USBPcap captures of
VPanel) and implemented in a small Python tool that **works on the real
machine**. The IoT plan should build on it, not redo the protocol work.

## Files (paths relative to the repo root; originally `srm20-control/`)

| File | What it is |
|---|---|
| `control/srm20.py` | Tool and library: CLI + `Machine` class. Python 3.13 standard library only (ctypes). |
| `control/test_srm20.py` | 41 unit tests with a simulator that replays real captured machine behaviour. |
| `docs/PROTOCOL.md` | Full protocol: transfers, status bits, commands, events. |
| `control/tools/usbdump.py`, `control/tools/actions.py` | Decoders for USBPcap `.pcapng` files (run in WSL `python3`). |
| `jobs/air-test.nc`, `jobs/air-test-spindle.nc` | Safe test jobs: two 20 mm squares 10 mm above the work origin. |

USB captures (VPanel doing each action) are in `captures/` (files `00`–`08`, `07c`).
They are kept locally and not tracked in git.

Run tests from `control/`: `py -m unittest test_srm20` (Windows Python is **not on PATH** as
`python`; use `py` or `"$env:LOCALAPPDATA\Programs\Python\Python313\python.exe"`).

## What the tool can do

| CLI command | Verified on the machine? |
|---|---|
| `list`, `status` | yes |
| `jog AXIS MM` (X/Y/Z, absolute move computed from current position) | yes |
| `view`, `home xy`, `home z` | yes |
| `spindle on [RPM]` / `spindle off` | yes |
| `send FILE --execute` (NC/RML job through the Windows print queue) | yes |
| `pause`, `resume`, `cancel` (while a job runs, from a second process) | yes |
| `watch` (read-only state monitor, 5 Hz) | yes (cover open/close, power-off detected) |
| `spindle-override [PCT]`, `feed-override [PCT]` | yes |
| Cover-open detection | yes |
| Refusing motion while homing / resume with cover open, "command refused" errors | unit-tested only |

Library use (same process, Windows only):

```python
import srm20
with srm20.UsbPrintDevice(srm20.find_srm20_path()) as dev:
    m = srm20.Machine(dev)
    m.identify()                      # always first (sets byte order)
    st = m.status()                   # Status: word0 state bits, flags, .idle, .describe()
    ext = m.full_extended_status()    # position (0.001 mm), feed, spindle, overrides
    m.position(); m.limits()
    cur, target = m.plan_jog("x", 1.0)    # refuses targets outside machine limits
    m.move_absolute(target); m.wait_idle()
    m.view(); m.move_to_origin(srm20.ORIGIN_XY)
    m.spindle(7000); m.spindle(0); m.spindle_override(100); m.feed_override(100)
    m.pause(); m.resume(); m.cancel()
srm20.spool_file(path, "Roland SRM-20")   # job upload; separate from the USB handle
```

The CLI wraps these with confirmations and state checks (`require_idle`,
cover checks) that a new interface should keep.

## Facts the plan must respect

1. **Windows host, wired USB (for the original CLI; superseded on the Pi by `control/usb_linux.py`, see "Linux / Pi results").** The code must run on the Windows PC the mill
   is plugged into. It uses Windows USB-printer IOCTLs and the print spooler.
   Any remote/IoT access needs a service on that PC (e.g. HTTP/MQTT bridge).
2. **Exclusive access.** Only one program can open the mill at a time. VPanel
   must be closed. A long-running service should own the device and serialise
   all commands; the CLI opens and closes it per command. Job upload goes
   through the print queue; pause/resume/cancel worked from a second process
   while the job ran. Whether the spooler can upload while a long-running
   service holds the USB handle open is **untested**.
3. **Reply reads need a buffer of at least 3 bytes** (Windows rejects 1).
   `Machine.read()` handles this.
4. **Status block lags one read.** Each `0x0100` read returns the snapshot
   from the previous read. Use `full_extended_status()` or poll continuously
   (VPanel polls every ~200 ms) and use the second reading onwards.
5. **Units:** machine coordinates, int32, 0.001 mm. Travel X 0–203.2,
   Y 0–152.4, Z −60.5–0 mm (Z 0 = top). The work origin (G54) is separate
   (`0x3203` read, `0x3336` write) and survives power-off.
6. **Key states** (`status().word0`): `0x82` idle; `0x980` homing after power-on
   (positions invalid, origin reads zeros, ~8 s); `0x983`/`0x10903` job
   running; `0x200a3` job paused by open cover; bit `0x20000` = cover open.
   Flag `0x10` = machine refused the last command.
7. **Cover:** opening it during a job pauses the job; resume is refused until
   it is closed. Jogging still works with the cover open while idle.
8. **Power off / unplug:** calls raise `OSError` (seen on the real PC:
   `WinError 5` Access is denied). On power-on the mill gets a new USB path,
   homes itself (~8 s) and ends at machine home X 0, Y 152.4, Z 0 (not where
   it was). A service must reopen with `find_srm20_path()` and wait for `0x82`.
9. **Overrides persist** after a job: feed override (10–200 %, `0x0258`) and
   spindle override (16–100 %, `0x3006`) keep their last value (seen: feed
   200 %, spindle 16 % at idle). Show them in the UI and reset to 100 before
   jobs; `send` already warns when they are not 100.
10. **Job end:** `0x983` → `0x83` → `0x82`. There is no progress counter from the
   machine; progress would have to be estimated (e.g. bytes sent / position vs
   the G-code path).

## Safety rules (keep these in any remote interface)

- Only send commands listed as confirmed in `PROTOCOL.md`. Unknown commands
  (e.g. `0x0281`) can overwrite calibration or move axes without checks.
- Keep the limit check, idle check and an explicit confirmation for motion,
  spindle start and job start. A remote UI should never start motion from a
  single unauthenticated request.
- The program cannot stop the machine if it crashes; Ctrl+C stops only the
  program. Keep the machine's physical controls reachable and do not rely on
  the network path for emergency stop.
- Real jobs (e.g. user's `.nc` files) contain `M03`/`M05` and cut at the work
  origin; `G54 Z0` = copper surface. Test new flows with the air-test files.

## Not implemented / unknown

- `0x025A` (sibling of the feed override in the DLL) never seen; don't send it.
- **Set origin** (`0x3336`): now in the library and CLI (`origin xy|z`), unit-tested, not yet sent to the real mill.
- **Continuous (hold-to-move) jog:** VPanel resends a 5 mm move every ~110 ms;
  not implemented.
- `0x0260` (sent before move-to-origin XY) and `0x0FFF` meanings unknown.
- Other machine errors besides "command refused" have never been observed.
- The code is a single module, not packaged; no service, API, auth or UI yet.

## Linux / Pi results

Status 2026-12-01 (evening): **spike run on the real mill from the Pi; `id`, `jog`, `origin` and both
air tests passed** (results in the table). The cover-hold observation is still pending. Everything below
the line "Verified without the mill" was checked against the simulator only. The hardware steps are Task 3 of
`docs/superpowers/plans/2026-12-01-fresadora-iot-demo.md` and take about 20 minutes.

### How to run the spike (user, at the mill)

No tool fitted, nothing on the bed, cover closed, VPanel not connected.

```bash
ssh pi-iot
sudo systemctl stop fresadora-control          # the service owns the USB device otherwise
cd /opt/fresadora
sudo -u fresadora python3 tools/pi_spike.py id
sudo -u fresadora python3 tools/pi_spike.py jog
sudo -u fresadora python3 tools/pi_spike.py origin
sudo -u fresadora python3 tools/pi_spike.py air /path/to/jobs/air-test.nc
sudo -u fresadora python3 tools/pi_spike.py air /path/to/jobs/air-test-spindle.nc
sudo -u fresadora python3 tools/pi_spike.py pause-test /path/to/jobs/air-test.nc
```

Then switch the service to the real mill: in `/etc/fresadora/control.env` set
`FRESADORA_ARGS=` (empty) and `sudo systemctl start fresadora-control`.

| Step | Expected | Result |
|---|---|---|
| `id` | `MFG:Roland;CMD:RML-1;MDL:SRM-20;…`, state `0x82`, position and origin printed | **OK**: `MFG:Roland;CMD:RML-1;MDL:SRM-20;DES:Roland SRM-20;`, `0x82`, little endian, home X 0 Y 152.4 Z 0, origin X 21.34 Y 26.13 Z −44.82 |
| `id` fails with `Resource busy` | `usblp` holds the device: `echo 'blacklist usblp' \| sudo tee /etc/modprobe.d/no-usblp.conf`, replug | not needed: no `Resource busy` |
| `jog` | X moves +1 mm and back | **OK**, 0.15 s each way |
| `origin` | read-back equals the write (first time `0x3336` is sent by our code) | **OK**, read-back equal |
| `air air-test.nc` | `0x983` → `0x83` → `0x82`, about 35 s | **OK**, 40.9 s including the travel from home |
| `air air-test-spindle.nc` | `0x10103` / `0x10903`, spindle reading ≈ 8400 | **OK**: `0x10103` then `0x10903`, spindle 8014, 44.3 s |
| `pause-test` | pause, resume and cancel take effect; note the delays printed | pause and resume **OK**; `Machine.cancel()` raised `machine refused command 0x0271` (state `0x40a3`), yet the mill was idle (`0x82`) a few seconds later with Z left at −26.36 |

Questions the output answers (write the numbers here):

- Bulk OUT packet size reported by `id`: **64**.
- Does `write_job` block until the mill consumes data, or return at once? It returns at once while the mill has room (270 bytes in 114 ms) and times out with 0 bytes (about 200 ms per try) while the mill is not taking data.
- With a long file, how many bytes does the mill take before writes start timing out (its buffer)? Not measured with a long file. With `M03` the mill took 256 bytes, then nothing for 8.5 s while the spindle spun up, then the rest.
- Spindle reading with `M03` and no VPanel: 3763 at start, 8014 at speed.
- Pause / resume / cancel latency: both commands acknowledged in 5 ms; state `0xa3` (paused) 1.4 s after the pause, **with Z raised to 0**; after resume the mill lowers Z again before continuing (still descending 5 s later). Cancel: see the table.

Extra observations asked for by the code review (5 minutes, during `air`):

- **Cover hold:** open and close the cover during the air test and send nothing. The state must
  stay paused (`0xa3`) until a resume. If the mill continues by itself, tell Claude: the service
  then has to send `0x0270` on every cover pause. _pending_
- **Job bit delay:** in the `air` output, how long after the first `write_job accepted …` line does
  the state change from `0x82` to `0x983`? (The service waits up to 5 s for it before it believes
  a cancel is complete.) Under one poll: `0x983` was already there on the first status read.
- **Read-after-command timing:** in `origin`, the "origin before" value must be the work origin,
  not the current position. If they are equal when they should not be, the busy flag is slower
  than the first status poll and `Machine.read` needs a settle delay. OK: origin read differs from the position, as it should.
- **Fallback without the Pi:** the same code runs from WSL on the laptop with the mill attached
  through `usbipd attach --wsl` (it is plain `pyusb`); useful to tell a Pi problem from a protocol
  problem before falling back to the Windows bridge.

**Gate:** if `id` or `air` cannot pass, stop: the fallback is the Windows bridge (spec §4, approach B).

### Verified without the mill (simulator, on the Pi)

- `fresadora-control --sim` runs as a systemd service; `control/tools/e2e_check.py` passes
  (upload/validate, arm, button, progress, cover pause, resume with button, cancel, jog,
  USB loss and recovery, journal replay, ACL blocking a forged button).
- 168 unit/integration tests in `control/`, 69 host tests in `esp32/`.

### Assumptions built into the service that the spike must confirm

1. A bulk write that times out transferred nothing (packet-sized writes make this exact). If
   the spike shows duplicated or missing G-code lines after a pause, this is the first suspect.
2. While the job is paused the mill simply stops accepting data; the service keeps polling and
   never treats that as a failure.
3. `0x0271` after `0x0272` is refused while the cover is open; the service retries once the
   cover closes (state shows `0x4000`).
4. After a USB loss the mill homes (`0x980`) and the service waits for `0x82` before reading the
   origin. If only the cable was pulled and the mill kept its job, the service pauses that
   orphan job and the dashboard offers "Liberar máquina".
