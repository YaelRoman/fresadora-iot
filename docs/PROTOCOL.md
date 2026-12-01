# Roland SRM-20 USB protocol (from VPanel captures, 2026-11-30)

Source: USBPcap captures in `captures/` (local only, not tracked in git).
Decoder: `python3 control/tools/actions.py tools <file.pcapng>` (finds the mill's USB address
automatically; it was 7, 8 and 9 in different captures).

Device: VID 0x0B75 (Roland DG), PID 0x039F, printer class 07/01/02,
bulk OUT ep 0x01, bulk IN ep 0x82. IEEE-1284 ID:
`MFG:Roland;CMD:RML-1;MDL:SRM-20;DES:Roland SRM-20;`

## Transfers

| Purpose | bmRequestType | bRequest | wValue | Data |
|---|---|---|---|---|
| Read (GET) | 0xC1 | 1 | command | reply |
| Command (SET) | 0x41 | 1 | command | `01 hi lo 00` + payload |
| Job data | bulk OUT | | | RML-1 / NC text |

Reading a value = SET cmd (no payload), poll GET 0x0001 until the busy flag
(0x40 in the flags low byte) clears, then GET 0x0003 for the reply. The flags
top byte is the length of the latest reply: it drops to 0 while a command is
busy (flags seen as 0x44/0x64) and is set when done. Reading does not clear it.
Read GET 0x0003 with a buffer of at least 3 bytes (VPanel uses 3 for 1-byte
replies; Windows rejects a 1-byte buffer with ERROR_INVALID_PARAMETER).

All integers little-endian (GET 0x0002 returns `01 00 34 12`).
Coordinates are signed int32 in **0.001 mm**, machine coordinates.

## Status

GET 0x0001 -> 8 bytes: u32 state, u32 flags (top byte = reply length).

State bits seen (meanings inferred from when they appear):

| Bit | Meaning |
|---|---|
| 0x01 | job active |
| 0x02 | ready; clear while the machine homes itself after power-on |
| 0x20 | paused (by 0x0270 or by opening the cover) |
| 0x80 | set when idle and during air-cut jobs (cleared in jobs with spindle) |
| 0x100 | spindle commanded on |
| 0x200 | cancelling |
| 0x400, 0x800 | axes moving (0x900 jog, 0xD00 origin/view/pause lift) |
| 0x4000 | cancelled (VPanel then sends 0x0271) |
| 0x10000 | spindle turning |
| 0x20000 | **front cover open** |

Typical states: `0x82` idle; `0x980` homing after power-on; `0x983` job
running; `0x83` job ending; `0x200a3` job paused by open cover; `0x20082` idle
with cover open; `0x10182` idle with spindle on.

Flags low byte: `0x40` command busy, `0x20` commanded move/pause running,
`0x10` **command refused** (seen for every resume while the cover was open),
`0x04` unknown (seen around reads).

GET 0x0100 -> 56 bytes (returns the snapshot taken at the PREVIOUS 0x0100 read; read twice for fresh data): +0 state, +4 flags, +8 six int32 machine position,
+0x20 u32 spindle reading, +0x24 u16 current feed (mm/min, = F × feed
override), +0x26 u8 feed override %, +0x27 u8 unknown (always 100),
+0x28 u8 spindle override %.

## Commands confirmed in captures

| Cmd | Dir | Payload | Effect |
|---|---|---|---|
| 0x0251 | read | 6×i32 | current machine position |
| 0x0262 | write | u32 0xFFFF + 6×i32 | move to absolute machine position (jog) |
| 0x025B | read | 12×i32 | travel limits: min (0,0,-60500…), max (203200,152400,0…) |
| 0x02C3 | read | u32 | read before every jog (always 0 seen) |
| 0x3003 | read | 2×u32 | spindle range (2000, 7000) |
| 0x3004 | write | u32 | spindle RPM (7000 = on, 0 = off) |
| 0x0258 | write | u8 | feed override %, 10..200 in steps of 10 (VPanel slider) |
| 0x3005 | read | u8 | spindle override % |
| 0x3006 | write | u8 | spindle override % |
| 0x3100 | read | u8 | polled during moves (1 seen) |
| 0x3203 | read | 6×i32 | G54 work origin (not current position) |
| 0x3336 | write | 6×i32 | set G54 work origin |
| 0x3500 | write | u16 0xFFFF | VIEW (Z up, table forward) |
| 0x3501 | write | u16 3, u16 axes, u16 0xFFFF | move to work origin; axes 3 = XY, 4 = Z |
| 0x0270 | write | none | pause job (Z lifts, spindle stops) |
| 0x0271 | write | none | resume (also sent after cancel to leave pause) |
| 0x0272 | write | none | cancel job (VPanel sends after pausing, then 0x0271) |

VPanel jog step sizes: x1 = 10 units (0.01 mm), x10 = 0.1 mm, x100 = 1 mm.
Continuous jog: every ~110 ms, read 0x0251 and send 0x0262 with target
current + 5 mm; releasing the button stops resending.
At the X− end VPanel sent X = −5.000 mm and the machine stopped at 0,
so the firmware clamps, but a client should clamp to 0x025B limits itself.

## Events (captures 05–08)

- **Job complete:** `0x983` → `0x83` → `0x82`. Current feed (+0x24) reads the
  job's F value in mm/min (300 for F300); it reads 0 when idle.
- **Cover opened during a job:** state gains 0x20000 and the machine pauses the
  job itself (`0x200a3`). VPanel sends 0x0271 every ~16 ms; each is refused
  (flag 0x10) until the cover is closed, then the job continues.
- **Cover open while idle:** state `0x20082`. Jogging still works.
- **Power off:** USB requests fail with USBD_STATUS_DEVICE_GONE (Windows I/O
  error). On power-on the mill re-enumerates at a new address, homes itself for
  ~8 s (`0x980`). While homing, positions are meaningless and 0x3203 (work
  origin) reads all zeros; both are valid again once the state is `0x82`.
  The work origin survives power-off.
- **Spindle override during a job (07c):** VPanel slider steps sent 0x3006 =
  100, 95, 83, 60, 40, 16 %. The spindle reading follows; feed is unaffected.
  The override **persists after the job ends** (still 60 % at idle).
- **Feed override during a job (07-feed-override-corrected):** 0x0258 = 90, 80
  … 10, back up to 200 %. Current feed followed exactly (F300 → 30 … 600
  mm/min). VPanel sometimes repeats the same value. It **persists after the
  job** (still 200 % at idle). No read command: use status byte +0x26.
- **Jobs that turn the spindle on (`M03`):** state `0x10103` while the
  spindle spins up, `0x10903` while moving, then `0x103` → `0x83` → `0x82`.
  The spindle reading (+0x20) is not RPM: about 8400 at a 7000 RPM setting.
- **VPanel's cancel** in capture 07: 0x0270 and 0x0272 13 ms apart without
  waiting, then 0x0271 once state shows 0x4000.

## Not seen / unknown

- 0x025A (DLL: u8 clamped 0–255, sibling of the feed override) and status
  byte +0x27: never seen changing.
- 0x0260 (sent with zeros before move-to-origin XY), 0x0FFF (read, 0).
- Other machine errors (only "command refused" has been seen).
