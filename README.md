# Fresadora IoT

Connected Roland SRM-20 desktop mill: a Raspberry Pi replaces VPanel and drives the mill over USB,
an ESP32 panel at the machine gives a physical start button, status light, buzzer and vibration
sensing, and a Node-RED dashboard lets you pick, arm, watch, pause and cancel jobs from a phone on
the local network. History is stored in MariaDB. Course project for *Internet de las Cosas*
(Ibero, Otoño 2026).

**Status (2026-12-01):** the control service, the panel firmware and the dashboard run end to end
against the simulator on the Pi; the first run on the real mill from the Pi is still pending
(`docs/HANDOFF-srm20.md`, "Linux / Pi results", and `docs/demo-checklist.md`).

## Layout

| Folder | Contents |
|---|---|
| `docs/` | Architecture (`ARQUITECTURA.md`, Spanish), USB protocol (`PROTOCOL.md`), control-layer handoff, design specs and plans |
| `control/` | SRM-20 library and CLI (`srm20.py`), `fresadora-control` service (`fresadora/`), simulator, tests, deploy files |
| `esp32/` | Panel firmware (MicroPython) |
| `node-red/` | Node-RED flows and dashboard |
| `db/` | MariaDB schema |
| `jobs/` | Seed job library (air-cut test files that stay 10 mm above the work origin) |
| `pcb/` | Panel PCB (KiCad) |
| `propuesta/` | Project proposal and figures |
| `spikes/` | Throwaway investigations (VPanel static analysis scripts and findings) |

## Safety

Only commands confirmed in `docs/PROTOCOL.md` are sent to the mill. Jobs start only with the physical
button at the machine. The network is not an emergency stop: keep the mill's cover and physical
controls within reach, and test new flows with the files in `jobs/`.

## Tests

```
python3 -m venv ~/fresadora-venv && ~/fresadora-venv/bin/pip install pyusb paho-mqtt matplotlib
cd control && ~/fresadora-venv/bin/python -m unittest discover -p 'test_*.py'
cd .. && ~/fresadora-venv/bin/python -m unittest esp32/test_panel_logic.py esp32/test_main_host.py
```

No mill is needed: `control/sim.py` replays the machine's behaviour from the USB captures.
`python3 -m fresadora.service --sim` runs the whole service on the simulator, and
`control/tools/e2e_check.py` checks it over the real broker.

## Run it

| Piece | Where | How |
|---|---|---|
| Broker users, ACL, tables | Pi | `db/README.md` |
| `fresadora-control` | Pi (systemd) | `./control/deploy/deploy.sh` |
| Panel firmware | ESP32 | `esp32/README.md`, `esp32/deploy.sh` |
| Dashboard | Node-RED on the Pi | `node-red/README.md` |
| First run on the mill | at the machine | `docs/HANDOFF-srm20.md` then `docs/demo-checklist.md` |

## Notice

Not affiliated with or endorsed by Roland DG. No Roland software, binaries or disassembly are
included; the protocol notes come from observing USB traffic for interoperability.
