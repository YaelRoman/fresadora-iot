#!/usr/bin/env python3
"""Builds docs/guia-hardware.pdf: the hardware-day guide with step-by-step
breadboard drawings of the operator panel.

    python3 docs/guia/gen_guia.py            # writes guia.html and the PDF (needs google-chrome)

The wiring is the one in esp32/README.md. Board units: 10 = one 2.54 mm pitch.
"""
from __future__ import annotations

import html
import math
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_HTML = HERE / "guia.html"
OUT_PDF = HERE.parent / "guia-hardware.pdf"

COLX = {"a": 45, "b": 55, "c": 65, "d": 75, "e": 85, "f": 115, "g": 125, "h": 135,
        "i": 145, "j": 155, "L+": 10, "L-": 20, "R+": 180, "R-": 190}
VIEW = (-78, 0, 356, 690)          # whole drawing: board plus margins for off-board parts

LEFT = ["3V3", "EN", "VP", "VN", "34", "35", "32", "33", "25", "26", "27", "14", "12",
        "GND", "13", "D2", "D3", "CMD", "5V"]
RIGHT = ["GND", "23", "22", "TX", "RX", "21", "GND", "19", "18", "5", "17", "16", "4",
         "0", "2", "15", "D1", "D0", "CLK"]
USED_L = {"3V3", "26", "5V"} | {"GND"}
USED_R = {"GND", "22", "21", "19", "18", "17", "16"}
PIN1_ROW = 44

C = dict(v33="#d62828", gnd="#1b1b1b", v5="#f08a00", red="#e0559b", amber="#d9a400",
         green="#2a9d3a", buz="#7b3fc4", col="#8a8f98", btn="#1f6fd6", scl="#f2c200",
         sda="#12a5b5")


def pt(ref):
    if isinstance(ref, tuple):
        return ref
    m = re.match(r"([a-j]|[LR][+-])(\d+)$", ref)
    return COLX[m[1]], 20 + 10 * int(m[2])


# ---------------------------------------------------------------- parts

def wire(a, b, color, bx=0, by=0, d=None):
    (x1, y1), (x2, y2) = pt(a), pt(b)
    if d is None:
        d = f"M{x1},{y1} C{x1 + bx},{y1 + by} {x2 + bx},{y2 + by} {x2},{y2}"
    return (f'<path d="{d}" fill="none" stroke="#000" stroke-opacity=".55" stroke-width="4.4" stroke-linecap="round"/>'
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="3" stroke-linecap="round"/>'
            f'<circle cx="{x1}" cy="{y1}" r="2.3" fill="#ddd" stroke="#333" stroke-width=".7"/>'
            f'<circle cx="{x2}" cy="{y2}" r="2.3" fill="#ddd" stroke="#333" stroke-width=".7"/>')


BANDS = {"330": ["#f08a00", "#f08a00", "#7a4a1e"], "1k": ["#7a4a1e", "#111", "#d62828"],
         "10k": ["#7a4a1e", "#111", "#f08a00"]}


def axial(a, b, body, extra):
    (x1, y1), (x2, y2) = pt(a), pt(b)
    length = math.hypot(x2 - x1, y2 - y1)
    ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
    bl = min(24, length - 10)
    return (f'<g transform="translate({x1},{y1}) rotate({ang})">'
            f'<line x1="0" y1="0" x2="{length}" y2="0" stroke="#9a9a9a" stroke-width="1.6"/>'
            f'<circle r="1.8" fill="#bbb" stroke="#333" stroke-width=".6"/>'
            f'<circle cx="{length}" r="1.8" fill="#bbb" stroke="#333" stroke-width=".6"/>'
            + body(length / 2 - bl / 2, bl) + extra + "</g>")


def resistor(a, b, value):
    def body(x0, bl):
        s = f'<rect x="{x0}" y="-3.6" width="{bl}" height="7.2" rx="3" fill="#e6cfa0" stroke="#7d6a45" stroke-width=".6"/>'
        for k, col in enumerate(BANDS[value]):
            s += f'<rect x="{x0 + bl * (0.18 + 0.17 * k)}" y="-3.6" width="{bl * 0.09}" height="7.2" fill="{col}"/>'
        s += f'<rect x="{x0 + bl * 0.80}" y="-3.6" width="{bl * 0.08}" height="7.2" fill="#c9a227"/>'
        return s
    return axial(a, b, body, "")


def diode(cathode, anode):
    def body(x0, bl):
        return (f'<rect x="{x0}" y="-3" width="{bl}" height="6" rx="2" fill="#e8652a" stroke="#7a2d0c" stroke-width=".6"/>'
                f'<rect x="{x0 + 2}" y="-3" width="3" height="6" fill="#111"/>')
    return axial(cathode, anode, body, "")


def capacitor(a, b):
    def body(x0, bl):
        return f'<ellipse cx="{x0 + bl / 2}" cy="0" rx="{bl / 2}" ry="4.4" fill="#e9a23b" stroke="#8a5a12" stroke-width=".6"/>'
    return axial(a, b, body, "")


def led(anode, cathode, color):
    (x1, y1), (x2, y2) = pt(anode), pt(cathode)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    return (f'<circle cx="{cx}" cy="{cy}" r="8.2" fill="{color}" stroke="#333" stroke-width=".8"/>'
            f'<circle cx="{cx - 2.5}" cy="{cy - 2.5}" r="2.6" fill="#fff" fill-opacity=".55"/>'
            f'<line x1="{cx - 6.5}" y1="{cy + 6.4}" x2="{cx + 6.5}" y2="{cy + 6.4}" stroke="#222" stroke-width="1.6"/>'
            f'<text x="{cx + 12}" y="{y1 + 1.5}" font-size="6" font-weight="700" fill="#b00020">+</text>')


def transistor():
    # legs in c10 (E), c11 (B), c12 (C); flat face toward column a
    s = ('<path d="M60,113 L60,147 L68,147 A17,17 0 0 0 68,113 Z" fill="#1c1c1c" stroke="#000" stroke-width=".6"/>'
         '<line x1="60" y1="113" x2="60" y2="147" stroke="#9aa" stroke-width="1.4"/>')
    for row, name in ((10, "E"), (11, "B"), (12, "C")):
        y = 20 + 10 * row
        s += (f'<circle cx="65" cy="{y}" r="1.7" fill="#bbb"/>'
              f'<text x="72" y="{y + 1.9}" font-size="5.2" font-weight="700" fill="#fff">{name}</text>')
    return s


def buzzer():
    return ('<circle cx="45" cy="275" r="23" fill="#1c1c1c" fill-opacity=".86" stroke="#000" stroke-width=".8"/>'
            '<circle cx="45" cy="275" r="4.5" fill="#444"/>'
            '<circle cx="45" cy="260" r="1.8" fill="#ccc"/><circle cx="45" cy="290" r="1.8" fill="#ccc"/>'
            '<text x="50" y="263" font-size="8" font-weight="700" fill="#fff">+</text>'
            '<text x="50" y="293" font-size="8" font-weight="700" fill="#fff">−</text>')


def devkit():
    s = ('<rect x="49" y="434" width="102" height="222" rx="3" fill="#20242b" stroke="#000" stroke-width=".8"/>'
         '<rect x="60" y="436" width="80" height="20" fill="#2e343d"/>'
         '<path d="M66,452 V441 H76 V452 H86 V441 H96 V452 H106 V441 H116 V452 H126 V441 H134" fill="none" stroke="#c9a227" stroke-width="1.6"/>'
         '<rect x="76" y="458" width="48" height="66" rx="2" fill="#c9ced6" stroke="#6d737c" stroke-width=".8"/>'
         '<text x="100" y="488" font-size="5.6" text-anchor="middle" fill="#333" font-weight="700">ESP32</text>'
         '<text x="100" y="496" font-size="4.6" text-anchor="middle" fill="#333">WROOM-32</text>'
         '<rect x="87" y="646" width="26" height="26" rx="2" fill="#b9bec6" stroke="#555" stroke-width=".8"/>'
         '<text x="100" y="662" font-size="5.4" text-anchor="middle" fill="#222" font-weight="700">USB</text>'
         '<text x="100" y="548" font-size="5" text-anchor="middle" fill="#8b93a0">antenna end = pin 1</text>')
    for k in range(19):
        y = 20 + 10 * (PIN1_ROW + k)
        for x, name, used, anchor, tx in ((55, LEFT[k], USED_L, "start", 61), (145, RIGHT[k], USED_R, "end", 139)):
            hot = name in used
            s += (f'<rect x="{x - 2.4}" y="{y - 2.4}" width="4.8" height="4.8" fill="#d4af37" stroke="#6b5310" stroke-width=".5"/>'
                  f'<text x="{tx}" y="{y + 1.9}" font-size="5.3" text-anchor="{anchor}" '
                  f'fill="{"#ffffff" if hot else "#7d8592"}" font-weight="{"700" if hot else "400"}">{name}</text>')
    return s


def button_part():
    return ('<rect x="-70" y="342" width="34" height="34" rx="5" fill="#d9dde3" stroke="#555" stroke-width=".9"/>'
            '<circle cx="-53" cy="359" r="11" fill="#2a9d3a" stroke="#14521d" stroke-width="1"/>'
            '<text x="-53" y="388" font-size="6" text-anchor="middle" fill="#222" font-weight="700">BUTTON</text>')


def mpu_part():
    s = ('<rect x="226" y="322" width="46" height="88" rx="3" fill="#1d4fa3" stroke="#0c2a5e" stroke-width=".9"/>'
         '<rect x="246" y="352" width="14" height="14" fill="#111"/>'
         '<text x="252" y="402" font-size="5.4" text-anchor="middle" fill="#fff" font-weight="700">GY-521</text>')
    for k, name in enumerate(["VCC", "GND", "SCL", "SDA", "XDA", "XCL", "AD0", "INT"]):
        y = 332 + 9 * k
        s += (f'<circle cx="231" cy="{y}" r="1.9" fill="#d4af37"/>'
              f'<text x="235" y="{y + 1.8}" font-size="4.8" fill="{"#fff" if k < 4 else "#9db4de"}" '
              f'font-weight="{"700" if k < 4 else "400"}">{name}</text>')
    return s


def base():
    s = ('<rect x="0" y="8" width="200" height="654" rx="4" fill="#f6f3e8" stroke="#8d8a7c" stroke-width="1"/>'
         '<rect x="93" y="12" width="14" height="646" fill="#e6e1d0"/>')
    for x, col in ((4, "#d62828"), (26, "#1f6fd6"), (174, "#d62828"), (196, "#1f6fd6")):
        s += f'<line x1="{x}" y1="34" x2="{x}" y2="646" stroke="{col}" stroke-width="1.1"/>'
    for x, t, col in ((10, "+", "#d62828"), (20, "−", "#1f6fd6"), (180, "+", "#d62828"), (190, "−", "#1f6fd6")):
        s += f'<text x="{x}" y="26" font-size="8" text-anchor="middle" fill="{col}" font-weight="700">{t}</text>'
    holes = []
    for row in range(1, 64):
        y = 20 + 10 * row
        for col in "abcdefghij":
            holes.append(f'<rect x="{COLX[col] - 1.5}" y="{y - 1.5}" width="3" height="3" rx=".7"/>')
        if 2 <= row <= 62:
            for rail in ("L+", "L-", "R+", "R-"):
                holes.append(f'<rect x="{COLX[rail] - 1.5}" y="{y - 1.5}" width="3" height="3" rx=".7"/>')
        bold = row % 5 == 0 or row == 1
        for x in (33.5, 166.5):
            s += (f'<text x="{x}" y="{y + 1.6}" font-size="{4.6 if bold else 3.6}" text-anchor="middle" '
                  f'fill="{"#333" if bold else "#999"}" font-weight="{"700" if bold else "400"}">{row}</text>')
    s += '<g fill="#5a5a55">' + "".join(holes) + "</g>"
    for col in "abcdefghij":
        s += f'<text x="{COLX[col]}" y="19" font-size="5" text-anchor="middle" fill="#444" font-weight="700">{col}</text>'
    return s


# ---------------------------------------------------------------- the build, step by step
# (step, layer, svg). Variant "10B" parts carry step 10 and tag "B"; "10A" parts tag "A".

PARTS = []


def add(step, layer, svg, tag=""):
    PARTS.append((step, layer, svg, tag))


add(1, 0, devkit())
add(2, 3, wire("a44", "L+43", C["v33"], by=-4))
add(2, 3, wire("a57", "L-57", C["gnd"]))
add(2, 3, wire("j44", "R-44", C["gnd"]))
add(2, 3, wire("L+2", "R+2", C["v33"], by=-22))
for r in (8, 16, 24):
    add(3, 1, resistor(f"f{r}", f"f{r + 4}", "330"))
for r, col in ((12, "#e23b3b"), (20, "#f0b400"), (28, "#35b54a")):
    add(4, 2, led(f"h{r}", f"h{r + 1}", col))
for r in (13, 21, 29):
    add(5, 3, wire(f"j{r}", f"R-{r}", C["gnd"]))
add(6, 3, wire("j52", "j8", C["red"], bx=62))
add(6, 3, wire("j54", "j16", C["amber"], bx=50))
add(6, 3, wire("j55", "j24", C["green"], bx=38))
add(7, 2, transistor())
add(7, 3, wire("a10", "L-10", C["gnd"]))
add(8, 1, resistor("b11", "b16", "1k"))
add(8, 1, resistor("c16", "c20", "10k"))
add(8, 3, wire("a20", "L-20", C["gnd"]))
add(8, 3, wire("j51", "e16", C["buz"],
               d="M155,530 C170,520 168,470 166,440 C164,412 100,420 100,380 L100,200 C100,186 96,180 85,180"))
add(9, 4, buzzer())
add(9, 3, wire("e12", "e27", C["col"], bx=10))
add(10, 3, wire("e24", "L+31", C["v33"], d="M85,260 C92,300 60,330 10,330"), "A")
add(10, 3, wire("e24", "a62", C["v5"],
                d="M85,260 C92,300 60,318 10,318 C-22,318 -22,340 -22,380 L-22,600 C-22,632 10,640 45,640"), "B")
add(10, 1, diode("d24", "d27"), "B")
add(11, 1, resistor("L+34", "b34", "10k"))
add(11, 1, capacitor("c34", "c36"))
add(11, 3, wire("a36", "L-36", C["gnd"], by=5))
add(11, 3, wire("e34", "a53", C["btn"], d="M85,360 C85,420 26,440 28,500 C29,532 36,550 45,550"))
add(12, 2, button_part())
add(12, 3, wire((-40, 352), "a34", C["btn"], d="M-40,352 C-10,352 20,344 45,360"))
add(12, 3, wire((-40, 366), "b36", C["col"], d="M-40,366 C-10,372 30,392 55,380"))
add(13, 2, mpu_part())
add(13, 3, wire((231, 332), "R+35", C["v33"], d="M231,332 C212,332 200,370 180,370"))
add(13, 3, wire((231, 341), "R-37", C["gnd"], d="M231,341 C214,345 210,390 190,390"))
add(13, 3, wire((231, 350), "j46", C["scl"], d="M231,350 C212,356 222,480 155,480"))
add(13, 3, wire((231, 359), "j49", C["sda"], d="M231,359 C216,366 228,510 155,510"))


def drawing(step, variant="A", final=False):
    """SVG content (no <svg> wrapper) of the board up to `step`; that step's parts in full colour."""
    out = [base()]
    chosen = [p for p in PARTS if p[0] <= step and p[3] in ("", variant)]
    for layer in range(5):
        for s, lay, svg, _ in chosen:
            if lay != layer:
                continue
            if final or s == step:
                out.append(svg)
            else:
                out.append(f'<g opacity="{1 if lay == 0 else 0.3}">{svg}</g>')
    return "".join(out)


def svg(content, box, cls, mark=None):
    x, y, w, h = box
    extra = ""
    if mark:
        mx, my, mw, mh = mark
        extra = (f'<rect x="{mx}" y="{my}" width="{mw}" height="{mh}" fill="none" stroke="#f06400" '
                 f'stroke-width="2" stroke-dasharray="7 4" rx="4"/>')
    return (f'<svg class="{cls}" viewBox="{x} {y} {w} {h}" xmlns="http://www.w3.org/2000/svg" '
            f'font-family="DejaVu Sans, Arial, sans-serif">{content}{extra}</svg>')


def chip(color):
    return f'<span class="chip" style="background:{color}"></span>'


def bands(value):
    return '<span class="bands">' + "".join(f'<i style="background:{c}"></i>' for c in BANDS[value]) + "</span>"


W = {k: chip(v) for k, v in C.items()}

STEPS = [
    dict(n="1", step=1, title="Seat the ESP32 DevKit", crop=(30, 420, 140, 262),
         parts=["1× ESP32 DevKit (module can reads ESP32-WROOM-32)", "1× 830-point breadboard"],
         rows=[("Left pin row", "column b, rows 44–62"), ("Right pin row", "column i, rows 44–62"),
               ("Antenna end (pin 1)", "row 44, toward the middle of the board"),
               ("USB connector", "hangs over the bottom edge")],
         notes=["<b>Go by the names printed on your board, not by position.</b> The drawing shows a 38-pin "
                "DevKitC V4. A 30-pin board has the same names in other places.",
                "A free hole must remain beside every pin (columns a and j). If your board is wider (25.4 mm) "
                "it covers one of them: put two breadboards side by side so the board bridges them, or use "
                "male-to-female jumpers straight onto the pins. The connections are the same.",
                "Leave the USB cable unplugged until the checks on the “finished” page are done."]),
    dict(n="2", step=2, title="Power rails", crop=(-10, 0, 220, 110), crop2=(-10, 425, 220, 180),
         parts=[f"2× red jumper {W['v33']}", f"2× black jumper {W['gnd']}"],
         rows=[(f"{W['v33']} a44 (pin <b>3V3</b>)", "left red rail (+)"),
               (f"{W['gnd']} a57 (pin <b>GND</b>, left row)", "left blue rail (−)"),
               (f"{W['gnd']} j44 (pin <b>GND</b>, right row)", "right blue rail (−)"),
               (f"{W['v33']} left red rail (+), top", "right red rail (+), top")],
         notes=["Both red rails now carry 3.3 V and both blue rails are ground.",
                "On many long breadboards each rail is cut in the middle (a gap in the red/blue line). "
                "If yours is, bridge the two halves of each rail with a short jumper."]),
    dict(n="3", step=3, title="LED resistors", crop=(100, 80, 100, 230),
         parts=[f"3× 330 Ω {bands('330')} (orange, orange, brown)"],
         rows=[("330 Ω", "f8 — f12"), ("330 Ω", "f16 — f20"), ("330 Ω", "f24 — f28")],
         notes=["Resistors have no polarity."]),
    dict(n="4", step=4, title="LEDs: red, amber, green", crop=(100, 80, 100, 230),
         parts=["1× red LED", "1× amber LED", "1× green LED"],
         rows=[("Red LED", "long leg h12, short leg h13"), ("Amber LED", "long leg h20, short leg h21"),
               ("Green LED", "long leg h28, short leg h29")],
         notes=["The <b>long leg</b> (anode, marked +) goes on the same row as the resistor. "
                "The short leg is on the flat side of the LED."]),
    dict(n="5", step=5, title="LED grounds", crop=(100, 80, 100, 230),
         parts=[f"3× short black jumper {W['gnd']}"],
         rows=[(f"{W['gnd']} j13", "right blue rail (−)"), (f"{W['gnd']} j21", "right blue rail (−)"),
               (f"{W['gnd']} j29", "right blue rail (−)")],
         notes=[]),
    dict(n="6", step=6, title="LED signal wires", crop=(100, 60, 125, 540),
         parts=[f"1× pink {W['red']}", f"1× yellow {W['amber']}", f"1× green {W['green']} (long jumpers)"],
         rows=[(f"{W['red']} j52 (pin <b>18</b>)", "j8 (red LED)"),
               (f"{W['amber']} j54 (pin <b>17</b>)", "j16 (amber LED)"),
               (f"{W['green']} j55 (pin <b>16</b>)", "j24 (green LED)")],
         notes=["Pins 16 and 17 only work for this on WROOM-32 modules."]),
    dict(n="7", step=7, title="Transistor", crop=(-5, 80, 105, 100),
         parts=["1× NPN transistor (2N2222 / PN2222, or BC547)", f"1× short black jumper {W['gnd']}"],
         rows=[("Emitter (E)", "c10"), ("Base (B)", "c11"), ("Collector (C)", "c12"),
               (f"{W['gnd']} a10", "left blue rail (−)")],
         notes=["<b>2N2222A / PN2222A:</b> flat face toward column a (as drawn).",
                "<b>BC547 or P2N2222A:</b> the legs are in the opposite order: turn it so the flat face "
                "looks toward column e.",
                "Check the leg order in your transistor's datasheet."]),
    dict(n="8", step=8, title="Buzzer drive from pin 19", crop=(-5, 90, 180, 160), crop2=(60, 380, 130, 170),
         parts=[f"1× 1 kΩ {bands('1k')} (brown, black, red)", f"1× 10 kΩ {bands('10k')} (brown, black, orange)",
                f"1× short black jumper {W['gnd']}", f"1× long purple jumper {W['buz']}"],
         rows=[("1 kΩ", "b11 — b16"), ("10 kΩ", "c16 — c20"),
               (f"{W['gnd']} a20", "left blue rail (−)"),
               (f"{W['buz']} j51 (pin <b>19</b>)", "e16")],
         notes=["The 10 kΩ keeps the transistor off while the ESP32 resets or is being flashed. "
                "Without it the buzzer can sound by itself."]),
    dict(n="9", step=9, title="Buzzer", crop=(-5, 90, 110, 220),
         parts=["1× passive buzzer", f"1× grey jumper {W['col']}"],
         rows=[("Buzzer +", "a24"), ("Buzzer −", "a27"),
               (f"{W['col']} e12 (collector)", "e27 (buzzer −)")],
         notes=["The + leg is marked on the case or is the longer one.",
                "If the legs are closer together than three rows, move the − leg up one row and move the "
                "grey wire to that row."]),
    dict(n="10A", step=10, variant="A", title="Buzzer supply — piezo buzzer", crop=(-10, 200, 115, 150),
         parts=[f"1× red jumper {W['v33']}"],
         rows=[(f"{W['v33']} e24 (buzzer +)", "left red rail (+), 3.3 V")],
         notes=["<b>Use this page only if the buzzer measures megaohms or “open”</b> between its legs.",
                "If it measures under about 200 Ω, skip this page and do 10B instead."]),
    dict(n="10B", step=10, variant="B", title="Buzzer supply — buzzer under 200 Ω", crop=(-40, 200, 145, 150),
         crop2=(-40, 560, 150, 100),
         parts=[f"1× long orange jumper {W['v5']}", "1× 1N4148 diode"],
         rows=[(f"{W['v5']} e24 (buzzer +)", "a62 (pin <b>5V</b> / VIN)"),
               ("1N4148, end with the black band", "d24 (buzzer + row)"),
               ("1N4148, other end", "d27 (buzzer − row)")],
         notes=["<b>Use this page instead of 10A</b> if the buzzer measures under about 200 Ω "
                "(electromagnetic). Fed from 3.3 V it resets the ESP32 at every beep and a job can never be armed.",
                "The diode's black band goes on the supply side (row 24).",
                "Do not connect row 24 to the red rail in this variant."]),
    dict(n="11", step=11, title="Button input on pin 26", crop=(-10, 320, 115, 250),
         parts=[f"1× 10 kΩ {bands('10k')} (4.7 kΩ also works)", "1× 100 nF ceramic capacitor (marked 104)",
                f"1× short black jumper {W['gnd']}", f"1× blue jumper {W['btn']}"],
         rows=[("10 kΩ", "left red rail (+) — b34"), ("100 nF", "c34 — c36"),
               (f"{W['gnd']} a36", "left blue rail (−)"),
               (f"{W['btn']} e34", "a53 (pin <b>26</b>)")],
         notes=["Row 34 is the button signal; row 36 is ground.",
                "The pull-up and the capacitor are what stop electrical noise from the spindle being read "
                "as a press. A false press with a job armed starts the cut."]),
    dict(n="12", step=12, title="Button", crop=(-78, 320, 185, 80),
         parts=["1× push button (normally open) with two wires"],
         rows=[("Button wire 1", "a34"), ("Button wire 2", "b36")],
         notes=["Either wire can go in either hole.",
                "On the machine, route this cable away from the spindle and the stepper motors."]),
    dict(n="13", step=13, title="Vibration sensor (GY-521 / MPU-6050)", crop=(140, 310, 138, 215),
         parts=["1× GY-521 module", "4× male-to-female jumpers"],
         rows=[(f"{W['v33']} VCC", "right red rail (+), 3.3 V"), (f"{W['gnd']} GND", "right blue rail (−)"),
               (f"{W['scl']} SCL", "j46 (pin <b>22</b>)"), (f"{W['sda']} SDA", "j49 (pin <b>21</b>)")],
         notes=["XDA, XCL, AD0 and INT stay unconnected.",
                "Feed it from 3.3 V, not 5 V.",
                "The firmware works without the sensor and finds it within 5 s when it is plugged in."]),
]


def step_page(s):
    variant = s.get("variant", "A")
    content = drawing(s["step"], variant)
    crops = [s["crop"]] + ([s["crop2"]] if "crop2" in s else [])
    full = svg(content, VIEW, "full", None)
    # mark every crop on the full view
    marks = "".join(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="#f06400" '
                    f'stroke-width="2" stroke-dasharray="7 4" rx="4"/>' for x, y, w, h in crops)
    full = full.replace("</svg>", marks + "</svg>")
    insets = "".join(svg(content, c, "inset") for c in crops)
    parts = "".join(f"<li>{p}</li>" for p in s["parts"])
    rows = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in s["rows"])
    notes = "".join(f"<li>{n}</li>" for n in s["notes"])
    return f"""
<section class="page step">
  <header><span class="num">{s['n']}</span><h2>{s['title']}</h2></header>
  <div class="cols">
    <div class="left">{full}<p class="cap">Whole board. New parts in full colour, earlier ones faded.
      The dashed box is the detail on the right.</p></div>
    <div class="right">
      <div class="parts"><h3>You need</h3><ul>{parts}</ul></div>
      <table class="conn"><tr><th>Part / from</th><th>Goes into</th></tr>{rows}</table>
      <div class="insets n{len(crops)}">{insets}</div>
      {'<ul class="notes">' + notes + '</ul>' if notes else ''}
    </div>
  </div>
</section>"""


def pre(text):
    return "<pre>" + html.escape(text.strip("\n")) + "</pre>"


CSS = """
@page { size: A4; margin: 11mm 12mm 12mm 12mm; }
* { box-sizing: border-box; }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 9.6pt; line-height: 1.38; color: #1c1c1c; margin: 0; }
.page { break-after: page; }
.page:last-child { break-after: auto; }
h1 { font-size: 24pt; margin: 0 0 2mm; }
h2 { font-size: 15pt; margin: 0 0 3mm; }
h3 { font-size: 10.5pt; margin: 4mm 0 1.5mm; }
p { margin: 0 0 2.2mm; }
ul, ol { margin: 0 0 2.5mm; padding-left: 5mm; }
li { margin-bottom: 1mm; }
code, pre { font-family: "DejaVu Sans Mono", monospace; font-size: 7.6pt; }
pre { background: #f2f3f5; border: 1px solid #d5d8dd; border-radius: 2mm; padding: 2mm 2.5mm; margin: 0 0 2.5mm;
      white-space: pre-wrap; word-break: break-all; line-height: 1.32; }
table { border-collapse: collapse; width: 100%; margin: 0 0 3mm; }
th, td { border: 1px solid #c9ccd2; padding: 1.2mm 1.8mm; text-align: left; vertical-align: top; }
th { background: #eceef2; font-size: 8.6pt; }
.warn { border-left: 1.4mm solid #d62828; background: #fdecec; padding: 2mm 3mm; margin: 0 0 3mm; border-radius: 1mm; }
.note { border-left: 1.4mm solid #1f6fd6; background: #eaf2fd; padding: 2mm 3mm; margin: 0 0 3mm; border-radius: 1mm; }
.sub { color: #555; font-size: 10.5pt; margin-bottom: 5mm; }
.sec { display: inline-block; background: #1c1c1c; color: #fff; border-radius: 1.5mm; padding: .3mm 2.4mm; margin-right: 2mm; }
.step header { display: flex; align-items: center; gap: 4mm; border-bottom: .6mm solid #1c1c1c; padding-bottom: 2mm; margin-bottom: 3mm; }
.step header h2 { margin: 0; font-size: 17pt; }
.num { background: #f2c200; border: .6mm solid #1c1c1c; border-radius: 3mm; min-width: 15mm; height: 13mm; padding: 0 2mm;
       display: inline-flex; align-items: center; justify-content: center; font-size: 19pt; font-weight: 700; }
.cols { display: flex; gap: 4mm; align-items: flex-start; }
.left { width: 100mm; flex: none; }
.right { flex: 1; min-width: 0; }
svg.full { width: 100mm; height: 193.8mm; display: block; }
.cap { font-size: 7.4pt; color: #666; margin-top: 1mm; }
.parts { background: #dcecfb; border: .5mm solid #5b93cf; border-radius: 2.5mm; padding: 2mm 3mm 1mm; margin-bottom: 3mm; }
.parts h3 { margin: 0 0 1mm; font-size: 9pt; text-transform: uppercase; letter-spacing: .04em; color: #1d4f86; }
.parts ul { list-style: none; padding: 0; margin: 0; }
.parts li { font-weight: 700; }
.conn td:first-child { width: 52%; }
.insets { display: flex; gap: 2mm; margin-bottom: 3mm; }
svg.inset { border: .5mm dashed #f06400; border-radius: 2mm; background: #fff; flex: 1; min-width: 0; max-height: 112mm; }
.insets.n2 svg.inset { max-height: 80mm; }
.tight { font-size: 8.7pt; } .tight th, .tight td { padding: .75mm 1.6mm; } .tight h3 { margin-top: 2mm; }
.notes { font-size: 8.8pt; }
.chip { display: inline-block; width: 6.5mm; height: 2.2mm; border-radius: 1.1mm; border: .25mm solid #333; vertical-align: middle; margin: 0 .6mm; }
.bands { display: inline-flex; gap: .5mm; background: #e6cfa0; border: .25mm solid #7d6a45; border-radius: 1.2mm; padding: .5mm 1.6mm; vertical-align: middle; }
.bands i { display: block; width: 1mm; height: 2.6mm; }
.two { display: flex; gap: 6mm; } .two > div { flex: 1; min-width: 0; }
.check td:last-child, .check th:last-child { width: 14mm; text-align: center; }
svg.final { width: 100mm; height: 193.8mm; display: block; }
"""


def build():
    intro = f"""
<section class="page">
  <h1>Fresadora IoT: hardware-day guide</h1>
  <p class="sub">From loose parts to a rehearsed demo. Sections 1 to 7, in the order to do them.</p>
  <div class="warn"><b>Status of what you are about to use.</b> Everything was built and tested against the
  simulator only. The mill has never been driven from the Pi, the panel's parts have never been wired, and
  nothing has been milled. Treat every “expected” result below as a prediction to confirm.</div>
  <table>
    <tr><th>#</th><th>Section</th><th>Time</th><th>Needs</th></tr>
    <tr><td>1</td><td>Build the panel circuit (steps 1–13) and check it</td><td>45 min</td><td>parts, multimeter</td></tr>
    <tr><td>2</td><td>Bench test of the panel</td><td>15 min</td><td>laptop, Pi</td></tr>
    <tr><td>3</td><td>Mill spike from the Pi — <b>the gate</b></td><td>20 min</td><td>mill, no tool fitted</td></tr>
    <tr><td>4</td><td>Switch the service to the real mill</td><td>5 min</td><td>mill</td></tr>
    <tr><td>5</td><td>Rehearsal of the demo</td><td>2 × 20 min</td><td>mill, phone</td></tr>
    <tr><td>6</td><td>Panel PCB (stretch)</td><td>1–2 h</td><td>calipers, copper board, tools</td></tr>
    <tr><td>7</td><td>Clean up access and optional items</td><td>5 min</td><td></td></tr>
  </table>

  <h2><span class="sec">1</span>Build the panel circuit</h2>
  <div class="two"><div>
  <h3>Parts</h3>
  <table>
    <tr><th>Qty</th><th>Part</th></tr>
    <tr><td>1</td><td>ESP32 DevKit, module <b>ESP32-WROOM-32</b></td></tr>
    <tr><td>1</td><td>830-point breadboard (63 rows)</td></tr>
    <tr><td>3</td><td>LED 5 mm: red, amber, green</td></tr>
    <tr><td>3</td><td>330 Ω {bands('330')}</td></tr>
    <tr><td>1</td><td>1 kΩ {bands('1k')}</td></tr>
    <tr><td>2</td><td>10 kΩ {bands('10k')}</td></tr>
    <tr><td>1</td><td>100 nF ceramic capacitor (104)</td></tr>
    <tr><td>1</td><td>NPN transistor: 2N2222, PN2222 or BC547</td></tr>
    <tr><td>1</td><td>Passive buzzer</td></tr>
    <tr><td>1</td><td>1N4148 diode (only if the buzzer is under 200 Ω)</td></tr>
    <tr><td>1</td><td>Push button, normally open, with two wires</td></tr>
    <tr><td>1</td><td>GY-521 (MPU-6050) module</td></tr>
    <tr><td>~16</td><td>Male-to-male jumpers; 4 male-to-female</td></tr>
  </table>
  </div><div>
  <h3>Two measurements before you start</h3>
  <ol>
    <li><b>Read the metal can on the ESP32.</b> It must say <code>ESP32-WROOM-32</code>. On WROVER and PICO
      modules pins 16 and 17 are taken by internal memory and cannot drive the LEDs.</li>
    <li><b>Measure the buzzer</b> with the multimeter, across its two legs:
      <ul><li>megaohms or “open” (piezo): use step <b>10A</b>;</li>
      <li>under about 200 Ω (electromagnetic, typically 16–50 Ω): use step <b>10B</b>.</li></ul>
      Write it down: ______ Ω</li>
  </ol>
  <h3>How to read the drawings</h3>
  <ul>
    <li>Rows are numbered 1–63, columns are a–e and f–j. “f8” is column f, row 8. The five holes
      a–e of a row are joined inside the board, and so are f–j.</li>
    <li>The long red and blue lines at the sides are the power rails. Any hole of a rail is equivalent.</li>
    <li>Wire colours are only a suggestion; they match the tables.</li>
    <li>For the ESP32, <b>the pin name printed on your board decides</b>, not its position in the drawing.</li>
    <li>Work with the USB cable unplugged.</li>
  </ul>
  <div class="note">Wiring reference in the repository: <code>esp32/README.md</code>, section “Cableado”.
  The breadboard positions here are one convenient layout of that same circuit.</div>
  </div></div>
</section>"""

    final = f"""
<section class="page step">
  <header><span class="num">✓</span><h2>Finished board, and checks before the USB cable</h2></header>
  <div class="cols">
    <div class="left" style="width:100mm">{svg(drawing(13, "A", final=True), VIEW, "final")}
      <p class="cap">Variant 10A (piezo buzzer). With 10B the red wire from row 24 is replaced by the orange
      wire to the 5V pin and the diode sits in d24–d27.</p></div>
    <div class="right">
      <h3>With the multimeter, nothing powered</h3>
      <table class="check">
        <tr><th>Check</th><th>OK</th></tr>
        <tr><td>Red rail to blue rail: <b>no</b> continuity (not a short)</td><td>☐</td></tr>
        <tr><td>Left blue rail to right blue rail: continuity</td><td>☐</td></tr>
        <tr><td>Left red rail to right red rail: continuity</td><td>☐</td></tr>
        <tr><td>Pin 3V3 to red rail: continuity</td><td>☐</td></tr>
        <tr><td>Row 34 (button signal) to blue rail: open; with the button pressed: continuity</td><td>☐</td></tr>
        <tr><td>Row 34 to red rail: about 10 kΩ</td><td>☐</td></tr>
        <tr><td>Row 16 (pin 19) to blue rail: about 10 kΩ</td><td>☐</td></tr>
        <tr><td>Each LED: long leg on the resistor's row</td><td>☐</td></tr>
        <tr><td>10B only: pin 5V to row 24: continuity; diode band on row 24</td><td>☐</td></tr>
      </table>
      <h3>Electrical reference</h3>
      {pre('''
3V3 --[10k]--+
GND --[BTN]--+-- GPIO26
GND --[100n]-+

GPIO16 --[330]-->|-- GND   green
GPIO17 --[330]-->|-- GND   amber
GPIO18 --[330]-->|-- GND   red

GPIO19 --+--[1k]-- B   NPN
         |         E -- GND
       [10k]       C -- (-) BUZZER (+) -- V_BZ
         |
        GND

V_BZ = 3V3 if the buzzer is piezo
V_BZ = 5V if it is under 200 ohm, with a
       1N4148 across it, band to V_BZ

GPIO21 -- SDA |
GPIO22 -- SCL | GY-521
3V3 -- VCC    |
GND -- GND    |
''')}
      <div class="warn">Only now plug in the USB cable. If any LED lights at once and stays, or the buzzer
      sounds continuously, unplug and recheck steps 7–10.</div>
    </div>
  </div>
</section>"""

    bench = f"""
<section class="page">
  <h2><span class="sec">2</span>Bench test of the panel (15 min)</h2>
  <div class="warn"><b>No job armed during the whole test.</b> With a job armed, the button starts the cut.</div>
  <p><b>Terminal A, on the Pi</b>, shows everything the panel publishes:</p>
  {pre('''
ssh pi-iot
R=ibero/iot/alumno08/fresadora
MQTT_CONTROL_PASS=$(sudo grep -m1 '^MQTT_CONTROL_PASS=' /etc/fresadora/credenciales.env | cut -d= -f2- | tr -d "\\"'")
mosquitto_sub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -t "$R/panel/#" -v
''')}
  <p><b>Terminal B, on the laptop</b> with the ESP32 on USB: <code>~/fresadora-venv/bin/mpremote connect /dev/ttyUSB0</code></p>
  <table class="check">
    <tr><th>#</th><th>Do</th><th>Expect</th><th>OK</th></tr>
    <tr><td>1</td><td>Terminal B: press Ctrl-C</td><td>Prompt <code>&gt;&gt;&gt;</code>, lights off. Terminal A: <code>panel/estado desconectado</code></td><td>☐</td></tr>
    <tr><td>2</td><td>Paste line (1), then (2)</td><td>Green, amber, red light for 1 s each, in that order, never two at once</td><td>☐</td></tr>
    <tr><td>3</td><td>Paste (3). For 6 s: rest, press, release, wiggle the cable</td><td><code>1</code> at rest, <code>0</code> pressed. No stray <code>0</code> when the cable moves</td><td>☐</td></tr>
    <tr><td>4</td><td>Paste (4). Touch the transistor afterwards</td><td>1 s silence, 0.4 s tone, silence. Transistor stays cold</td><td>☐</td></tr>
    <tr><td>5</td><td>Paste the lines of (5), sensor flat on the table</td><td><code>[104]</code>; <code>0x68</code> (0x70, 0x71, 0x72, 0x98 are clones that also work); acceleration near (0, 0, ±1). <code>[]</code> means SDA/SCL swapped or no VCC</td><td>☐</td></tr>
    <tr><td>6</td><td>Ctrl-D (restarts the panel). Tap the sensor</td><td>Terminal A: <code>en_linea</code>; <code>latido</code> every second with <code>"mpu": true</code>; <code>vibracion</code> with <code>rms_g</code> under ~0.05 at rest, <code>pico_g</code> rising on a tap</td><td>☐</td></tr>
    <tr><td>7</td><td><b>Brownout test.</b> In a second Pi session (same <code>R=</code> and <code>MQTT_CONTROL_PASS=</code> lines) run (7)</td><td>Five beeps. In terminal A <code>seq</code> and <code>uptime_ms</code> keep counting and <code>desconectado</code> never appears. If the panel restarts: the buzzer is pulling 3.3 V down, go to step 10B</td><td>☐</td></tr>
    <tr><td>8</td><td>Button, panel running: a) one press; b) hold 5 s; c) ten quick presses; d) power up with the button held</td><td>a) exactly one <code>panel/boton</code> line; b) still one; c) ten, numbered consecutively; d) none</td><td>☐</td></tr>
    <tr><td>9</td><td>Unplug the sensor's VCC for 1 s, plug it back</td><td><code>"mpu": false</code>, then <code>true</code> within ~5 s</td><td>☐</td></tr>
    <tr><td>10</td><td>On the Pi: <code>sudo systemctl restart fresadora-control</code></td><td>Solid green light</td><td>☐</td></tr>
  </table>
</section>
<section class="page">
  <h2>Lines to paste for the bench test</h2>
  <p>In the panel's REPL (terminal B, after the Ctrl-C of step 1):</p>
  {pre('''
# (1)
from machine import Pin, PWM, I2C; import time
# (2) LEDs one by one
for n in (16,17,18): p=Pin(n,Pin.OUT,value=1); time.sleep(1); p.value(0)
# (3) button: 60 readings, one every 100 ms
b=Pin(26,Pin.IN,Pin.PULL_UP)
for _ in range(60): print(b.value(), end=' '); time.sleep_ms(100)
# (4) buzzer: silence - tone - silence
w=PWM(Pin(19),freq=2000,duty_u16=0); time.sleep(1); w.duty_u16(16384); time.sleep_ms(400); w.duty_u16(0)
# (5) MPU-6050
i=I2C(0,scl=Pin(22),sda=Pin(21),freq=100000); print(i.scan())
hex(i.readfrom_mem(0x68,0x75,1)[0])
i.writeto_mem(0x68,0x6B,b'\\x01'); i.writeto_mem(0x68,0x1C,b'\\x10'); time.sleep_ms(100)
import panel_logic; panel_logic.accel_g(i.readfrom_mem(0x68,0x3B,6))
''')}
  <p>On the Pi:</p>
  {pre('''
# (7) the longest beep, five times
for k in 1 2 3 4 5; do
  mosquitto_pub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -q 1 -t "$R/panel/cmd" \\
    -m "{\\"v\\":1,\\"id\\":\\"banco-$(date +%s%N)\\",\\"luz\\":\\"rojo\\",\\"buzzer\\":\\"pausa\\",\\"armado_id\\":null}"
  sleep 1
done
''')}
  <p>The false-press test (2 minutes with the spindle and steppers running, zero <code>boton</code> lines) needs the
  mill: it is in section 4. Full table to fill in: <code>esp32/PRUEBA-EN-BANCO.md</code>.</p>
</section>"""

    spike = f"""
<section class="page">
  <h2><span class="sec">3</span>Mill spike from the Pi (20 min) — the gate</h2>
  <div class="warn"><b>Setup:</b> mill on and connected to the Pi by USB, <b>no tool fitted</b>, bed empty, cover
  closed, VPanel not connected anywhere. Every step that moves asks for <code>y</code> first.</div>
  {pre('''
ssh pi-iot
sudo systemctl stop fresadora-control          # otherwise the service owns the USB device
cd /opt/fresadora
sudo -u fresadora python3 tools/pi_spike.py id
sudo -u fresadora python3 tools/pi_spike.py jog
sudo -u fresadora python3 tools/pi_spike.py origin
sudo -u fresadora python3 tools/pi_spike.py air /var/lib/fresadora/pruebas/air-test.nc
sudo -u fresadora python3 tools/pi_spike.py air /var/lib/fresadora/pruebas/air-test-spindle.nc
sudo -u fresadora python3 tools/pi_spike.py pause-test /var/lib/fresadora/pruebas/air-test.nc
''')}
  <table class="check">
    <tr><th>Step</th><th>Expect</th><th>Result</th></tr>
    <tr><td><code>id</code> (no motion)</td><td><code>MFG:Roland;CMD:RML-1;MDL:SRM-20;…</code>, state <code>0x82</code>, position, work origin and limits printed. Check the work origin leaves 20 mm of travel in X and Y: the air test draws two 20 mm squares 10 mm above it</td><td></td></tr>
    <tr><td><code>id</code> fails with <code>Resource busy</code></td><td>Run <code>echo 'blacklist usblp' | sudo tee /etc/modprobe.d/no-usblp.conf</code>, replug the USB cable, retry</td><td></td></tr>
    <tr><td><code>jog</code></td><td>X moves +1 mm and back</td><td></td></tr>
    <tr><td><code>origin</code></td><td>The value read back equals the value written. “Origin before” is the work origin, not the current position</td><td></td></tr>
    <tr><td><code>air air-test.nc</code></td><td><code>0x983</code> → <code>0x83</code> → <code>0x82</code>, about 35 s</td><td></td></tr>
    <tr><td>During that air test: open and close the cover, send nothing</td><td>State stays paused until a resume. <b>If the mill continues by itself, stop and tell Claude:</b> the service needs a change before any real cut</td><td></td></tr>
    <tr><td><code>air air-test-spindle.nc</code></td><td><code>0x10103</code> / <code>0x10903</code>, spindle reading about 8400</td><td></td></tr>
    <tr><td><code>pause-test</code></td><td>Pause at 5 s, resume at 10 s, cancel at 15 s all take effect</td><td></td></tr>
  </table>
  <h3>Numbers to write into <code>docs/HANDOFF-srm20.md</code>, “Linux / Pi results”</h3>
  <ul>
    <li>Bulk OUT packet size printed by <code>id</code> (64 expected): ______</li>
    <li>Time per 4096-byte chunk in <code>air</code>: ______</li>
    <li>Delay from the first <code>write_job accepted</code> line to state <code>0x983</code>: ______ (the service allows 5 s)</li>
    <li>Spindle reading with M03: ______</li>
    <li>Pause / resume / cancel delays: ______ / ______ / ______</li>
  </ul>
  <div class="warn"><b>Gate.</b> If <code>id</code> or <code>air</code> cannot pass, stop here. The fallback is the Windows
  bridge (design spec §4, approach B). To tell a Pi problem from a protocol problem, the same script runs from
  WSL on the laptop with the mill attached through <code>usbipd attach --wsl</code>.</div>

</section>
<section class="page">
  <h2><span class="sec">4</span>Switch the service to the real mill</h2>
  {pre('''
sudo sed -i 's/^FRESADORA_ARGS=.*/FRESADORA_ARGS=/' /etc/fresadora/control.env
sudo systemctl restart fresadora-control
journalctl -u fresadora-control -n 20 --no-pager     # expect "mill opened" and "mill ready"
sudo python3 /opt/fresadora/tools/doctor.py          # expect "Todo listo", no SIMULADOR line
''')}
  <ul>
    <li>The SIM badge disappears from the dashboard's Máquina page.</li>
    <li><b>False-press test:</b> spindle and steppers running for 2 minutes, button cable in its final route,
      nobody touching the button. Watch <code>mosquitto_sub … -t "$R/panel/boton" -v</code>: it must print nothing.
      If it prints a line, move the cable and recheck the capacitor and pull-up before using the panel.</li>
    <li>Back to the simulator at any time: set <code>FRESADORA_ARGS=--sim</code> and restart the service.</li>
  </ul>
  <h3>Before each rehearsal run</h3>
  <table class="check">
    <tr><th>#</th><th>Check</th><th>Expect</th><th>OK</th></tr>
    <tr><td>0.1</td><td>Mill on, USB to the Pi, bed empty, cover closed</td><td>Finishes its start-up (about 8 s)</td><td>☐</td></tr>
    <tr><td>0.2</td><td><code>FRESADORA_ARGS=</code> empty and the service restarted</td><td>Log shows <code>mill opened</code> and <code>mill ready</code></td><td>☐</td></tr>
    <tr><td>0.3</td><td>Panel powered</td><td>Green light; the dashboard says the panel is online</td><td>☐</td></tr>
    <tr><td>0.4</td><td><code>sudo python3 /opt/fresadora/tools/doctor.py</code></td><td>“Todo listo”, no SIMULADOR line</td><td>☐</td></tr>
    <tr><td>0.5</td><td>Phone on <code>IoT-08</code>, dashboard open and logged in</td><td>Trabajo page in LISTO; Máquina without the SIMULADOR badge</td><td>☐</td></tr>
  </table>
</section>"""

    rehearsal = f"""
<section class="page tight">
  <h2><span class="sec">5</span>Rehearsal (twice)</h2>
  <p>First run with <b>no tool</b> and <code>air-test.nc</code>; second run with <code>air-test-spindle.nc</code>.
  Phone on the <code>IoT-08</code> network, open <code>http://192.168.100.113:1880/dashboard/fresadora-trabajo</code>.
  The login is in <code>sudo cat /etc/fresadora/credenciales.env</code> (<code>DASHBOARD_USER</code>, <code>DASHBOARD_PASS</code>).</p>
  <div class="note">The network is not an emergency stop. The cover and the mill's own controls are the protection.</div>
  <table class="check">
    <tr><th>#</th><th>Do</th><th>Expect</th><th>1st</th><th>2nd</th></tr>
    <tr><td>1</td><td>Biblioteca: upload <code>air-test.nc</code></td><td>Appears with a preview and about 32 s</td><td></td><td></td></tr>
    <tr><td>2</td><td>Upload a file containing a line <code>S7000</code></td><td>Rejected: <code>código no permitido: S7000</code></td><td></td><td></td></tr>
    <tr><td>3</td><td>Máquina: jog X +1 mm</td><td>Asks for confirmation; the mill moves 1 mm</td><td></td><td></td></tr>
    <tr><td>4</td><td>Move to the start point; “Fijar origen XY”, “Fijar origen Z”</td><td>The origin shown changes; event <code>origen_fijado</code></td><td></td><td></td></tr>
    <tr><td>5</td><td>Biblioteca: “Armar”</td><td>ARMADO with a countdown; panel amber and one beep</td><td></td><td></td></tr>
    <tr><td>6</td><td>Wait 60 s without pressing</td><td>Back to LISTO (<code>armado_expirado</code>); panel green</td><td></td><td></td></tr>
    <tr><td>7</td><td>Arm again and press the panel button</td><td>CORTANDO; panel red; the mill starts</td><td></td><td></td></tr>
    <tr><td>8</td><td>Watch progress and vibration</td><td>Bar advances; chart gets a reading every second</td><td></td><td></td></tr>
    <tr><td>9</td><td>Open the cover</td><td>The mill pauses by itself; PAUSADO, reason “tapa”; pause beep</td><td></td><td></td></tr>
    <tr><td>10</td><td>Cover still open: “Reanudar”</td><td>Refused: cover open</td><td></td><td></td></tr>
    <tr><td>11</td><td>Close the cover, “Reanudar”, press the button</td><td>ARMADO → CORTANDO; continues where it was</td><td></td><td></td></tr>
    <tr><td>12</td><td>Unplug the ESP32</td><td>PAUSADO, reason “panel”, in under 3 s</td><td></td><td></td></tr>
    <tr><td>13</td><td>Replug the ESP32, “Reanudar”, button</td><td>Continues</td><td></td><td></td></tr>
    <tr><td>14</td><td>“Pausar”, then “Cancelar”</td><td>Z rises, spindle stops; LISTO; event <code>cancelado</code></td><td></td><td></td></tr>
    <tr><td>15</td><td>Historial</td><td>The job with all its events in order</td><td></td><td></td></tr>
    <tr><td>16</td><td>Arm, button, let it finish</td><td><code>terminado</code>; panel green and a double beep</td><td></td><td></td></tr>
  </table>
  <h3>Robustness</h3>
  <table class="check">
    <tr><th>#</th><th>Do</th><th>Expect</th><th>1st</th><th>2nd</th></tr>
    <tr><td>R1</td><td>During a cut: <code>sudo systemctl stop nodered</code>; wait for the end; start it again</td><td>The cut goes on; afterwards the history completes itself</td><td></td><td></td></tr>
    <tr><td>R2</td><td>During a cut: <code>sudo systemctl restart fresadora-control</code></td><td>Job <code>interrumpido</code>; the mill is left paused; the dashboard offers “Liberar máquina”</td><td></td><td></td></tr>
    <tr><td>R3</td><td>“Liberar máquina”</td><td>The mill cancels and returns to ready</td><td></td><td></td></tr>
    <tr><td>R4</td><td>During a cut: switch the mill off</td><td>FALLA; panel red blinking; after power-on and homing it returns to LISTO and does <b>not</b> resume</td><td></td><td></td></tr>
    <tr><td>R5</td><td>Press the button with nothing armed</td><td>Nothing happens (event <code>boton_ignorado</code>)</td><td></td><td></td></tr>
    <tr><td>R6</td><td>Set the origin near X maximum and arm</td><td>Rejected: does not fit from the origin</td><td></td><td></td></tr>
    <tr><td>R7</td><td>Someone opens the dashboard without the password</td><td>Asked for user and password</td><td></td><td></td></tr>
  </table>
  <p>Same list, with the Z0-probe steps: <code>docs/demo-checklist.md</code>.</p>
</section>"""

    pcb = f"""
<section class="page">
  <h2><span class="sec">6</span>Panel PCB (stretch)</h2>
  <div class="warn">The board has not been milled or assembled, and two of its assumptions are unverified:
  the DevKit row spacing (assumed 25.4 mm) and which pin row is on which side. Measure before cutting copper.</div>
  <ol>
    <li><b>Row spacing.</b> With calipers, measure across the outside of the two pin rows and subtract 0.64 mm.
      Expect 22.86, 25.4 or 27.94 mm. Also check: 19 pins per row.</li>
    <li><b>Pin names.</b> Antenna up, seen from above: top-left <code>3V3</code>, top-right <code>GND</code>; left row
      pin 10 = <code>26</code>, pin 14 = <code>GND</code>; right row pin 3 = <code>22</code>, 6 = <code>21</code>,
      7 = <code>GND</code>, 8 = <code>19</code>, 9 = <code>18</code>, 11 = <code>17</code>, 12 = <code>16</code>.
      If the two rows are swapped the placement has to be redone: tell Claude.</li>
    <li><b>Buzzer:</b> distance between its pins, and which one is +. <b>GY-521:</b> header order VCC, GND, SCL, SDA,
      XDA, XCL, AD0, INT. <b>Terminal block:</b> 5.0 or 5.08 mm.</li>
    <li><b>Decide the buzzer supply.</b> The board feeds the buzzer from 3.3 V and has no 10 kΩ on pin 19, no
      button pull-up and no 100 nF. If your buzzer is under 200 Ω (step 10B), the board design needs changing
      before milling.</li>
    <li><b>Regenerate:</b>
      {pre('''
cd pcb/panel
./build.sh --row 22.86        # your measurement; also --buzzer <mm>, --gy-dx <mm>
''')}
      It must end with <code>TODO BIEN</code>. It rewrites <code>jobs/panel/*.nc</code>.</li>
    <li><b>Upload</b> the new files from the dashboard's Biblioteca, replacing the three already there. The
      library shows them grouped in milling order.</li>
    <li><b>Mill</b>, on a sacrificial board, blank stock at least 72 × 58 mm and 1.6 mm thick:</li>
  </ol>
  <table>
    <tr><th>#</th><th>File</th><th>Tool</th><th>Depth</th><th>Time</th></tr>
    <tr><td>1</td><td><code>panel_1_traces_vbit.nc</code></td><td>30° V-bit, 0.1 mm tip</td><td>−0.08 mm</td><td>15 min</td></tr>
    <tr><td>2</td><td><code>panel_2_holes.nc</code></td><td>1/32" flat end mill</td><td>−1.8 mm</td><td>5 min</td></tr>
    <tr><td>3</td><td><code>panel_3_outline.nc</code></td><td>same end mill</td><td>−1.8 mm, 3 passes</td><td>4 min</td></tr>
  </table>
  <ul>
    <li>Origin (X0 Y0) is the lower-left corner of the board; Z0 is the copper surface.</li>
    <li>After each tool change set Z0 on the copper again. Do not touch X and Y.</li>
    <li>The outline goes 0.4 mm outside the origin: leave at least 1 mm of stock around it.</li>
    <li>Steps 2 and 3 cut through the board.</li>
  </ul>
  <p>Assembly order and the full list of things to verify: <code>pcb/README.md</code>.</p>

  <h2><span class="sec">7</span>Clean up and optional items</h2>
  <p><b>Remove Claude's temporary access</b> (do this last; the commands above use <code>ssh pi-iot</code>). On the Pi:</p>
  {pre('''
sudo rm /etc/sudoers.d/90-claude-temp
sed -i '/claude-temp-pi/d' ~/.ssh/authorized_keys
''')}
  <p>On the laptop: <code>rm ~/.ssh/id_ed25519_pi_claude*</code> and delete the <code>Host pi-iot</code> block from
  <code>~/.ssh/config</code>.</p>
  <ul>
    <li><b>CI:</b> copy <code>docs/propuestas/ci-tests.yml</code> to <code>.github/workflows/tests.yml</code> and push
      with a token that has the <code>workflow</code> scope.</li>
    <li><b>Pull request:</b> <code>gh pr create --base main --head demo-impl</code>.</li>
    <li><b>Old MQTT user:</b> the course user from the earlier practices can still publish to every topic,
      including a button press. Restricting it needs the list of topics Práctica 3 uses.</li>
    <li><b>Architecture document:</b> read sections 4–12 of <code>docs/ARQUITECTURA.md</code> before handing it in.</li>
    <li>The test journal in <code>/var/lib/fresadora/diario-pruebas-20261201/</code> on the Pi can be deleted.</li>
  </ul>
</section>"""

    body = intro + "".join(step_page(s) for s in STEPS) + final + bench + spike + rehearsal + pcb
    OUT_HTML.write_text(f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
                        f'<title>Fresadora IoT: hardware-day guide</title><style>{CSS}</style></head>'
                        f'<body>{body}</body></html>', encoding="utf-8")
    subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu",
                    "--no-pdf-header-footer", f"--print-to-pdf={OUT_PDF}", OUT_HTML.as_uri()],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(OUT_PDF)


if __name__ == "__main__":
    sys.exit(build())
