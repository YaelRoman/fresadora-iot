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
_WORD = re.compile(r"([A-Za-z])([-+]?(?:\d+\.?\d*|\.\d+))")
_CODE = re.compile(r"\d{1,3}")
_BAD_IN_COMMENT = set("[]\"'")
MAX_COORD_MM = 1000.0
MAX_FEED = 3000.0
REQUIRED_SETUP = (21, 90, 54)      # mm, absolute, work coordinates: the bounds assume all three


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
    """Yield (line_number, words) or raise ValueError(reason).

    Deliberately strict: a word is a letter glued to its number, words are
    separated by blanks, and nothing else may be on the line. Anything the
    mill could read differently from us is refused rather than guessed.
    """
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        for comment in _COMMENT.findall(line):
            if _BAD_IN_COMMENT & set(comment):
                raise ValueError("comentario con [ ] o comillas")
        line = _COMMENT.sub(" ", line)
        if "(" in line or ")" in line:
            raise ValueError(f"comentario sin cerrar (línea {number})")
        words = []
        for token in line.split():
            match = _WORD.fullmatch(token)
            if not match:
                raise ValueError(f"código no permitido: {token[:20]}")
            words.append((match.group(1).upper(), match.group(2)))
        yield number, words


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


def _number(value: float) -> str:
    return f"{value:.3f}"


def check(data: bytes) -> Checked:
    """Validate a job and rebuild it in one canonical spelling.

    The stored text is written from the parsed words (upper case, `G00`/`G01`,
    three decimals, one group of words per line, comments dropped, CRLF), in
    the same style as the PCB files already milled on this machine, so what the
    mill receives is exactly what was checked.
    """
    if not data or not data.strip():
        return _bad("archivo vacío")
    if len(data) > MAX_BYTES:
        return _bad("archivo demasiado grande")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return _bad("no es ASCII")
    if any((ord(c) < 32 and c not in "\r\n\t") or ord(c) == 127 for c in text):
        return _bad("no es ASCII")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    low = [math.inf] * 3
    high = [-math.inf] * 3
    used = [False] * 3
    out: list[str] = []
    setup: set[int] = set()
    mode = None
    feed = 0.0
    spindle = ended = False
    try:
        for number, words in _parse("\n".join(lines)):
            if not words:
                continue
            if ended:
                return _bad(f"código después de M30 (línea {number})")
            letters = [letter for letter, _ in words]
            for letter in set(letters):
                if letter != "G" and letters.count(letter) > 1:
                    return _bad(f"{letter} repetida en la línea {number}")
            codes: list[str] = []
            axes: list[str] = []
            feed_word = ""
            motion = None
            for letter, value in words:
                name = f"{letter}{value}"
                if letter in "GM":
                    if not _CODE.fullmatch(value):
                        return _bad(f"código no permitido: {name}")
                    code = int(value)
                    if code not in (ALLOWED_G if letter == "G" else ALLOWED_M):
                        return _bad(f"código no permitido: {name}")
                    if letter == "G" and code in (0, 1):
                        if motion is not None:
                            return _bad(f"dos movimientos en la línea {number}")
                        motion = code
                    elif letter == "G":
                        setup.add(code)
                        codes.append(f"G{code:02d}")
                    else:
                        if len(words) > 1:
                            return _bad(f"{name} debe ir solo en su línea ({number})")
                        spindle = spindle or code == 3
                        ended = ended or code == 30
                        codes.append(f"M{code:02d}")
                elif letter == "F":
                    feed = float(value)
                    if not 0 < feed <= MAX_FEED:
                        return _bad(f"avance inválido: {name}")
                    feed_word = f"F{feed:.0f}" if feed == int(feed) else f"F{feed:.1f}"
                elif letter in "XYZ":
                    index = "XYZ".index(letter)
                    number_value = float(value)
                    if abs(number_value) > MAX_COORD_MM:
                        return _bad(f"coordenada fuera de rango: {name[:20]}")
                    low[index] = min(low[index], number_value)
                    high[index] = max(high[index], number_value)
                    used[index] = True
                    axes.append(f"{letter}{_number(number_value)}")
                else:
                    return _bad(f"código no permitido: {name}")
            if motion is not None:
                mode = motion
            if axes:
                if mode is None:
                    return _bad(f"movimiento sin G00/G01 (línea {number})")
                missing = [f"G{c}" for c in REQUIRED_SETUP if c not in setup]
                if missing:
                    return _bad(f"falta {' '.join(missing)} antes del primer movimiento")
                if mode == 1 and feed <= 0:
                    return _bad(f"G01 sin avance F (línea {number})")
            out.extend(codes)
            if axes:
                words_out = [f"G{mode:02d}"] + axes + ([feed_word] if feed_word else [])
                out.append(" ".join(words_out))
            elif feed_word or motion is not None:
                out.append(" ".join(([f"G{motion:02d}"] if motion is not None else [])
                                    + ([feed_word] if feed_word else [])))
    except ValueError as error:
        return _bad(str(error))
    if not ended:
        return _bad("sin M30")
    normalised = "\r\n".join(out) + "\r\n"

    seconds = cut = 0.0
    for move in moves(normalised):
        distance = math.dist(move.start, move.end)
        seconds += distance / move.feed * 60
        if not move.rapid:
            cut += distance
    return Checked(
        True, "", normalised,
        tuple(low[i] if used[i] else 0.0 for i in range(3)),
        tuple(high[i] if used[i] else 0.0 for i in range(3)),
        seconds, len(out), spindle, cut)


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
    figure, axes = pyplot.subplots(figsize=(4, 4), dpi=120)
    try:
        figure.patch.set_facecolor("#10151c")
        axes.set_facecolor("#10151c")
        if rapids:
            axes.add_collection(LineCollection(rapids, colors="#7f93a8", linewidths=1.0,
                                               linestyles="dashed"))
        if cuts:
            axes.add_collection(LineCollection(cuts, colors="#4fc3f7",
                                               linewidths=2.2 if len(cuts) < 400 else 1.2,
                                               capstyle="round"))
        axes.plot([0], [0], marker="+", color="#ffb74d", markersize=16, markeredgewidth=2.4)
        axes.autoscale()
        axes.margins(0.08)
        axes.set_aspect("equal", adjustable="datalim")
        axes.tick_params(colors="#9fb0c3", labelsize=8)
        for spine in axes.spines.values():
            spine.set_color("#2c3a4a")
        axes.set_xlabel("X mm", color="#9fb0c3", fontsize=8)
        axes.set_ylabel("Y mm", color="#9fb0c3", fontsize=8)
        axes.grid(True, color="#1e2936", linewidth=0.5)
        figure.tight_layout(pad=0.6)
        figure.savefig(png_path, facecolor=figure.get_facecolor())
    finally:
        pyplot.close(figure)
