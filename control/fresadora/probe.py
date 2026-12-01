"""Z0 probing (stretch 1): find the surface by electrical contact, in small steps.

Pure search logic; the service supplies the three callables. Units are machine
units (0.001 mm). Z grows upwards, so going down means smaller numbers.
"""
from __future__ import annotations

from typing import Callable


class ProbeError(RuntimeError):
    pass


def find_surface(move_z: Callable[[int], None], z_now: Callable[[], int],
                 touching: Callable[[], bool], coarse: int = 100, fine: int = 10,
                 back_off: int = 200, max_travel: int = 3000) -> int:
    """Return the Z where the tool first touches, then leave it `back_off` above.

    Goes down in `coarse` steps until contact, lifts `back_off`, then comes down
    again in `fine` steps. Raises ProbeError (after lifting back to the start)
    when nothing is touched within `max_travel`, and when the probe already
    reads contact before moving (clips shorted or tool on the surface).
    """
    if touching():
        raise ProbeError("la sonda ya marca contacto antes de bajar; revisa las pinzas")
    start = z_now()
    z = start
    while not touching():
        if start - z >= max_travel:
            move_z(start)
            raise ProbeError(f"sin contacto tras {max_travel / 1000:.1f} mm; se regresó a la altura inicial")
        z -= min(coarse, max_travel - (start - z))
        move_z(z)
    z += back_off
    move_z(z)
    if touching():
        move_z(start if start > z else z + back_off)
        raise ProbeError("la sonda sigue en contacto después de subir; revisa las pinzas")
    floor = z - back_off - fine      # the coarse pass touched here: never go deeper
    while not touching():
        if z - fine < floor:
            move_z(start)
            raise ProbeError("se perdió el contacto en la pasada fina; se regresó a la altura inicial")
        z -= fine
        move_z(z)
    surface = z
    move_z(surface + back_off)
    return surface
