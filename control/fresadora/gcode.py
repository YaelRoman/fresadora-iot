"""G-code checks for uploaded jobs: allowed words, bounds, time estimate, preview.

Only what the SRM-20 jobs of this project use is accepted (spec section 3):
G00 G01 G21 G90 G54 M03 M05 M30 F plus X/Y/Z values, ASCII, `( )` comments
without brackets or quotes. Reasons are in Spanish because the dashboard shows them.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

RAPID_MM_MIN = 1800.0
MAX_BYTES = 8 * 1024 * 1024
ALLOWED_G = {0, 1, 21, 54, 90}
ALLOWED_M = {3, 5, 30}
UNITS_PER_MM = 1000

_COMMENT = re.compile(r"\(([^()]*)\)")
_WORD = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
_BAD_IN_COMMENT = set("[]\"'")


@dataclass(frozen=True)
class Checked:
    ok: bool
    reason: str
    text: str = ""
    min_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    max_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    seconds: float = 0.0
    lines: int = 0
    spindle: bool = False
    cut_mm: float = 0.0     # length of G01 moves


@dataclass(frozen=True)
class Move:
    rapid: bool
    start: tuple[float, float, float]
    end: tuple[float, float, float]
    feed: float


def _bad(reason: str) -> Checked:
    return Checked(False, reason)


def _parse(text: str):
    """Yield (line_number, words) or raise ValueError(reason)."""
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        for comment in _COMMENT.findall(line):
            if _BAD_IN_COMMENT & set(comment):
                raise ValueError("comentario con [ ] o comillas")
        line = _COMMENT.sub(" ", line)
        if "(" in line or ")" in line:
            raise ValueError(f"comentario sin cerrar (línea {number})")
        words = _WORD.findall(line)
        rest = _WORD.sub("", line).strip()
        if rest:
            raise ValueError(f"código no permitido: {rest.split()[0][:20]}")
        yield number, [(letter.upper(), value) for letter, value in words]


def _word_name(letter: str, value: str) -> str:
    return f"{letter}{value}"


def moves(text: str) -> list[Move]:
    """Tool path of an already checked file (unknown start = first coordinate given)."""
    result: list[Move] = []
    position: list[float | None] = [None, None, None]
    rapid, feed = True, 0.0
    for _, words in _parse(text.replace("\r", "")):
        target = list(position)
        moved = False
        for letter, value in words:
            if letter == "G" and int(float(value)) in (0, 1):
                rapid = int(float(value)) == 0
            elif letter == "F":
                feed = float(value)
            elif letter in "XYZ":
                target["XYZ".index(letter)] = float(value)
                moved = True
        if not moved:
            continue
        start = tuple(t if p is None else p for p, t in zip(position, target))
        position = target
        if any(v is None for v in target):
            continue        # not all axes known yet: nothing to draw or time
        end = tuple(target)
        start = tuple(e if s is None else s for s, e in zip(start, end))
        result.append(Move(rapid, start, end, RAPID_MM_MIN if rapid else feed))
    return result


def check(data: bytes) -> Checked:
    if not data or not data.strip():
        return _bad("archivo vacío")
    if len(data) > MAX_BYTES:
        return _bad("archivo demasiado grande")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return _bad("no es ASCII")
    if any(ord(c) < 32 and c not in "\r\n\t" for c in text):
        return _bad("no es ASCII")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    normalised = "\r\n".join(line.rstrip() for line in lines) + "\r\n"

    low = [math.inf] * 3
    high = [-math.inf] * 3
    mode = None
    feed = 0.0
    spindle = ended = False
    try:
        for number, words in _parse("\n".join(lines)):
            if ended and words:
                return _bad(f"código después de M30 (línea {number})")
            has_axis = False
            for letter, value in words:
                name = _word_name(letter, value)
                if letter == "G":
                    code = float(value)
                    if code != int(code) or int(code) not in ALLOWED_G:
                        return _bad(f"código no permitido: {name}")
                    if int(code) in (0, 1):
                        mode = int(code)
                elif letter == "M":
                    code = float(value)
                    if code != int(code) or int(code) not in ALLOWED_M:
                        return _bad(f"código no permitido: {name}")
                    spindle = spindle or int(code) == 3
                    ended = ended or int(code) == 30
                elif letter == "F":
                    feed = float(value)
                    if feed <= 0:
                        return _bad(f"avance inválido: {name}")
                elif letter in "XYZ":
                    index = "XYZ".index(letter)
                    number_value = float(value)
                    low[index] = min(low[index], number_value)
                    high[index] = max(high[index], number_value)
                    has_axis = True
                else:
                    return _bad(f"código no permitido: {name}")
            if has_axis:
                if mode is None:
                    return _bad(f"movimiento sin G00/G01 (línea {number})")
                if mode == 1 and feed <= 0:
                    return _bad(f"G01 sin avance F (línea {number})")
    except ValueError as error:
        return _bad(str(error))
    if not ended:
        return _bad("sin M30")

    seconds = cut = 0.0
    for move in moves(normalised):
        distance = math.dist(move.start, move.end)
        seconds += distance / move.feed * 60
        if not move.rapid:
            cut += distance
    return Checked(
        True, "", normalised,
        tuple(0.0 if v == math.inf else v for v in low),
        tuple(0.0 if v == -math.inf else v for v in high),
        seconds, len(lines), spindle, cut)


def fits(checked: Checked, origin, low, high) -> bool:
    """True when origin + job bounds stay inside the travel limits (machine units)."""
    return not out_of_travel(checked, origin, low, high)


def out_of_travel(checked: Checked, origin, low, high) -> str:
    """Spanish description of the first axis that leaves the travel, or ''."""
    for index, axis in enumerate("XYZ"):
        start = origin[index] + round(checked.min_mm[index] * UNITS_PER_MM)
        end = origin[index] + round(checked.max_mm[index] * UNITS_PER_MM)
        if start < low[index] or end > high[index]:
            return (f"{axis} iría de {start / UNITS_PER_MM:.1f} a {end / UNITS_PER_MM:.1f} mm "
                    f"(recorrido {low[index] / UNITS_PER_MM:.1f} a {high[index] / UNITS_PER_MM:.1f})")
    return ""


def render_preview(text: str, png_path: Path) -> None:
    """Top view of the tool path: G01 solid, G00 dashed and light."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    from matplotlib.collections import LineCollection

    path = moves(text)
    cuts = [(m.start[:2], m.end[:2]) for m in path if not m.rapid and m.start[:2] != m.end[:2]]
    rapids = [(m.start[:2], m.end[:2]) for m in path if m.rapid and m.start[:2] != m.end[:2]]
    figure, axes = pyplot.subplots(figsize=(4, 4), dpi=110)
    try:
        figure.patch.set_facecolor("#10151c")
        axes.set_facecolor("#10151c")
        if rapids:
            axes.add_collection(LineCollection(rapids, colors="#5b6b7d", linewidths=0.7,
                                               linestyles="dashed"))
        if cuts:
            axes.add_collection(LineCollection(cuts, colors="#4fc3f7", linewidths=1.1))
        axes.plot([0], [0], marker="+", color="#ffb74d", markersize=11, markeredgewidth=1.6)
        axes.autoscale()
        axes.margins(0.08)
        axes.set_aspect("equal", adjustable="datalim")
        axes.tick_params(colors="#9fb0c3", labelsize=7)
        for spine in axes.spines.values():
            spine.set_color("#2c3a4a")
        axes.set_xlabel("X mm", color="#9fb0c3", fontsize=7)
        axes.set_ylabel("Y mm", color="#9fb0c3", fontsize=7)
        axes.grid(True, color="#1e2936", linewidth=0.5)
        figure.tight_layout(pad=0.6)
        figure.savefig(png_path, facecolor=figure.get_facecolor())
    finally:
        pyplot.close(figure)
