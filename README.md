# Fresadora IoT

Connected Roland SRM-20 desktop mill: a Raspberry Pi replaces VPanel and drives the mill over USB,
an ESP32 panel at the machine gives a physical start button, status light, buzzer and vibration
sensing, and a Node-RED dashboard lets you pick, arm, watch, pause and cancel jobs from a phone on
the local network. History is stored in MariaDB. Course project for *Internet de las Cosas*
(Ibero, Otoño 2026).

**Status:** in development. The USB protocol is reverse engineered and the control library works on
the real machine from Windows; the Pi port, services, panel and dashboard are being built.

## Layout

| Folder | Contents |
|---|---|
| `docs/` | Architecture (`ARQUITECTURA.md`, Spanish), USB protocol (`PROTOCOL.md`), control-layer handoff, design specs and plans |
| `control/` | SRM-20 library and CLI (`srm20.py`), tests with a simulator, USB capture decoders |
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
cd control
python3 -m unittest test_srm20
```

## Notice

Not affiliated with or endorsed by Roland DG. No Roland software, binaries or disassembly are
included; the protocol notes come from observing USB traffic for interoperability.
