#!/usr/bin/env python3
"""Hardware checkpoint for the Pi (plan Task 3). Run ON the Pi, at the mill:

  python3 tools/pi_spike.py id                  device ID, status, status block (no motion)
  python3 tools/pi_spike.py jog                 X +1 mm, then X -1 mm
  python3 tools/pi_spike.py origin              read 0x3203, write the same value back, read again
  python3 tools/pi_spike.py air FILE            run an air-test job, printing the state
  python3 tools/pi_spike.py pause-test FILE     start, pause at 5 s, resume at 10 s, cancel at 15 s

Before running: stop the service (sudo systemctl stop fresadora-control), no
tool fitted, nothing on the bed, VPanel not connected. Every step that moves
asks for `y` first. Write what you see into docs/HANDOFF-srm20.md "Linux / Pi results".
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import srm20  # noqa: E402
from usb_linux import PyUsbDevice  # noqa: E402

CHUNK = 4096


def ask(message: str) -> bool:
    print(message)
    return input("Type y to continue: ").strip().lower() == "y"


def open_machine():
    device = PyUsbDevice()
    machine = srm20.Machine(device)
    machine.identify()
    return device, machine


def show(machine) -> srm20.Status:
    status = machine.status()
    print(f"state 0x{status.word0:x} flags 0x{status.flags:08x}: {status.describe()}")
    return status


def step_id() -> int:
    device, machine = open_machine()
    with device:
        print(f"device id: {device.device_id()}")
        print(f"byte order: {'little' if machine.order == '<' else 'big'} endian, "
              f"bulk OUT packet size {device.packet_size}")
        show(machine)
        ext = machine.full_extended_status()
        print(f"position {srm20.mm(ext.values)} mm, feed {ext.field_24}, spindle {ext.field_20}, "
              f"overrides feed {ext.raw[srm20.EXT_FEED_OVERRIDE]} % "
              f"spindle {ext.raw[srm20.EXT_SPINDLE_OVERRIDE]} %")
        print(f"raw: {ext.raw.hex()}")
        print(f"work origin {srm20.mm(machine.work_origin())} mm")
        low, high = machine.limits()
        print(f"limits {srm20.mm(low)} .. {srm20.mm(high)} mm")
    return 0


def step_jog() -> int:
    device, machine = open_machine()
    with device:
        srm20.require_idle(show(machine))
        for distance in (1.0, -1.0):
            current, target = machine.plan_jog("x", distance)
            if not ask(f"Move X from {srm20.mm(current)} to {srm20.mm(target)} mm"):
                return 1
            began = time.monotonic()
            machine.move_absolute(target)
            machine.wait_idle()
            print(f"now at {srm20.mm(machine.position())} mm ({time.monotonic() - began:.2f} s)")
    return 0


def step_origin() -> int:
    device, machine = open_machine()
    with device:
        srm20.require_idle(show(machine))
        before = machine.work_origin()
        print(f"origin before: {before}  ({srm20.mm(before)} mm)")
        if not ask("Write the SAME origin back with 0x3336 (nothing should change)"):
            return 1
        machine.set_origin(before)
        after = machine.work_origin()
        print(f"origin after:  {after}  ({srm20.mm(after)} mm)")
        print("OK: read-back equals the write" if after == before else "MISMATCH")
    return 0 if after == before else 2


def run_job(path: Path, script: list[tuple[float, str]]) -> int:
    data = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    device, machine = open_machine()
    with device:
        status = show(machine)
        srm20.require_idle(status)
        if status.has(srm20.STATE_COVER_OPEN):
            raise srm20.SRM20Error("the cover is open; close it first")
        print(f"feed override -> {machine.feed_override(100)} %, "
              f"spindle override -> {machine.spindle_override(100)} %")
        if not ask(f"Send {path.name} ({len(data)} bytes). The mill WILL MOVE"
                   + (" and the SPINDLE WILL TURN" if b"M03" in data or b"M3" in data else "")):
            return 1
        began = time.monotonic()
        offset, last, last_print = 0, None, 0.0
        pending = list(script)
        seen_job = False
        try:
            while True:
                now = time.monotonic() - began
                if offset < len(data):
                    t0 = time.monotonic()
                    accepted = device.write_job(data[offset:offset + CHUNK], 200)
                    took = time.monotonic() - t0
                    offset += accepted
                    print(f"{now:7.2f} s  write_job accepted {accepted} bytes in {took * 1000:.0f} ms "
                          f"({offset}/{len(data)})")
                while pending and now >= pending[0][0]:
                    _, action = pending.pop(0)
                    t0 = time.monotonic()
                    print(f"{now:7.2f} s  >>> {action}")
                    if action == "cancel":
                        machine.cancel()
                    else:
                        getattr(machine, action)()
                    print(f"          {action} acknowledged in {(time.monotonic() - t0) * 1000:.0f} ms")
                ext = machine.full_extended_status()
                state = ext.status.word0
                seen_job = seen_job or bool(state & srm20.STATE_JOB)
                key = (state, ext.field_20 // 200)
                if key != last or now - last_print > 2:
                    print(f"{now:7.2f} s  0x{state:x} {ext.status.describe():<34} "
                          f"{srm20.mm(ext.values)} feed={ext.field_24} spindle={ext.field_20}")
                    last, last_print = key, now
                if offset >= len(data) and seen_job and ext.status.idle and not pending:
                    print(f"job finished in {now:.1f} s")
                    return 0
                time.sleep(0.2)
        except KeyboardInterrupt:
            print("Ctrl+C: cancelling the job")
            machine.cancel()
            return 1


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in ("id", "jog", "origin", "air", "pause-test"):
        print(__doc__)
        return 2
    try:
        if argv[1] == "id":
            return step_id()
        if argv[1] == "jog":
            return step_jog()
        if argv[1] == "origin":
            return step_origin()
        if len(argv) < 3:
            print("FILE is required")
            return 2
        script = [(5.0, "pause"), (10.0, "resume"), (15.0, "cancel")] if argv[1] == "pause-test" else []
        return run_job(Path(argv[2]), script)
    except (srm20.SRM20Error, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        if "busy" in str(error).lower():
            print("hint: the kernel usblp driver may hold the device: "
                  "echo 'blacklist usblp' | sudo tee /etc/modprobe.d/no-usblp.conf", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
