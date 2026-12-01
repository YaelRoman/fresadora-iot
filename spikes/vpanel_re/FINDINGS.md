# VPanel reverse-engineering feasibility: static findings

Date: 2026-11-18. Target: VPanel for SRM-20 v1.10 and `SRM20ControlAPI.dll`, installed in
`C:\Program Files (x86)\VPanel for SRM20`.

**Status: promising, not proven.** This was static analysis only. VPanel was not run, the mill was not
connected, and no command has been sent to a machine. Command meanings below are not established unless stated.

## Confirmed from the binaries

- Both files are native 32-bit x86 (not .NET). VPanel looks up the DLL's three exported API getters by name.
- Exports: `GetSRM20ControlAPI`, `GetRemoteControlAPI`, `GetRemoteConnectAPI`. Each returns a C++ object with a
  method table: about 70 methods for SRM20Control, 19 for RemoteControl, 9 for RemoteConnect.
- Most SRM20Control methods are thin wrappers over numbered machine commands (table below).
- The DLL holds all direct device access: `CreateFileA`, `ReadFile`, `WriteFile`, `DeviceIoControl`, and the
  Windows print-spooler calls. It looks up the device under `Enum\USB` and `Enum\USBPRINT`.
- `DeviceIoControl` codes: `0x220038`, `0x22003C`, `0x16000C`. The first two match the Windows USB printer
  vendor set/get commands (from memory of `usbprint.h`, check against the WDK header). Their buffers hold a
  one-byte request and a two-byte value, which fits a USB vendor control transfer.
- VPanel has explicit machine states: Ready, Busy, Move, Pause, CoverOpen, Initialize.
- The binaries mention `Roland SRM-20 Simulator` and `USB Simulator ...` events. Whether a usable simulator
  ships with this install is unknown. Only the two binaries are in the folder.

## Machine command IDs found

Length is bytes for SET. For GET, the listed length is multiplied by 4 (32-bit values).

| Direction | IDs (length) |
|---|---|
| GET | 0x207(1), 0x230(1), 0x23A(1), 0x251(6), 0x253(6), 0x25B(12), 0x25E(6), 0x265(6), 0x27C(1), 0x279(1), 0x280(6), 0x3000(1), 0x3001(1), 0x3003(2), 0x3106(6), 0x3202(6) |
| SET | 0x258(1), 0x25A(1), 0x260(28), 0x262(28), 0x263(28), 0x264(28), 0x272(0), 0x273(0), 0x274(0), 0x276(1), 0x29A(1), 0x29B(0), 0x2C4(0), 0x2E6(0), 0x337(0), 0x350(8), 0x351(8), 0x352(8), 0xFFB(0), 0xFFD(2), 0x3006(1, clamped 0 to 255), 0x3101(1), 0x3201(3), 0x3469(1) |

Hypotheses to test, not facts: six-value GETs may be per-axis data such as position, and the 28-byte SETs
(a coordinate-system-like value plus six 32-bit values) may be moves or origin commands.

## Not yet known

- Which ID does what, especially spindle on/off and speed, jog, set origin, pause, cancel, position.
- How commands are framed on the wire, and whether they use bulk or vendor control transfers.
- Whether NC files can be streamed from Linux, and how job progress is reported.
- Whether the machine accepts these commands from a host other than Windows `usbprint`.

## Go / no-go test

1. Install USBPcap and Wireshark. Connect the mill to this PC, with no tool fitted and nothing on the bed.
2. Capture one VPanel action at a time: connect, idle polling, position display, each jog direction,
   spindle on/off, spindle slider, set origin (XY and Z), feed override, a tiny air-cut NC job, pause, resume,
   cancel, cover open and close.
3. Label each capture and map it to the IDs above.
4. From the Raspberry Pi with libusb, replay in this order: read-only status and position, a small jog,
   spindle, then a tiny air-cut job with pause and cancel.

**Go for full VPanel replacement** if the Pi can read position and status, jog, set origin, control the spindle,
stream an NC file, and pause and stop it reliably. **No-go or reduced scope** if spindle or stop cannot be
reproduced safely. Stopping must work before any cutting test.

Do not redistribute Roland's binaries or disassembly with the project. `re1.py` and `re3.py` regenerate the
analysis from the installed copy, and need `pefile` and `capstone`.
