"""MQTT contract (spec section 5.5): topic names and payload builders."""
from __future__ import annotations

import uuid
from collections import OrderedDict
from datetime import datetime, timezone

import srm20

ROOT = "ibero/iot/alumno08/fresadora"
VERSION = 1
ONLINE, OFFLINE = "en_linea", "desconectado"
UNITS_PER_MM = 1000


def topic(name: str) -> str:
    return f"{ROOT}/{name}"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class DuplicateFilter:
    """Remembers the last `size` ids; `seen` is True the second time an id shows up."""

    def __init__(self, size: int = 256):
        self.size = size
        self._ids: OrderedDict[str, None] = OrderedDict()

    def seen(self, id: str) -> bool:
        if id in self._ids:
            return True
        self._ids[id] = None
        while len(self._ids) > self.size:
            self._ids.popitem(last=False)
        return False


def mm(values) -> list[float]:
    return [round(v / UNITS_PER_MM, 3) for v in values[:3]]


def machine_state_payload(status, ext=None, origin=None, limits=None) -> dict:
    """Retained `maquina/estado`. `status` None = the mill is not connected."""
    if status is None:
        return {"v": VERSION, "conectada": False, "lista": False, "descripcion": "desconectada",
                "tapa": "desconocida"}
    payload = {
        "v": VERSION,
        "conectada": True,
        "lista": status.idle,
        "palabra": status.word0,
        "flags": status.flags & 0xFF,
        "descripcion": status.describe(),
        "tapa": "abierta" if status.has(srm20.STATE_COVER_OPEN) else "cerrada",
        "husillo": status.has(srm20.STATE_SPINDLE_TURNING),
        "inicializando": not status.has(srm20.STATE_READY),
    }
    if ext is not None:
        payload.update({
            "posicion_mm": mm(ext.values),
            "avance_mm_min": ext.field_24,
            "lectura_husillo": ext.field_20,
            "override_avance": ext.raw[srm20.EXT_FEED_OVERRIDE],
            "override_husillo": ext.raw[srm20.EXT_SPINDLE_OVERRIDE],
        })
        if origin is not None:
            payload["posicion_trabajo_mm"] = mm([p - o for p, o in zip(ext.values, origin)])
    if origin is not None:
        payload["origen_mm"] = mm(origin)
    if limits is not None:
        payload["limites_mm"] = [mm(limits[0]), mm(limits[1])]
    return payload


def job_state_payload(job, extra: dict | None = None) -> dict:
    payload = {
        "v": VERSION,
        "estado": job.state,
        "trabajo_id": job.job_id,
        "motivo": job.reason,
        "reanudando": job.resuming,
    }
    payload.update(extra or {})
    return payload


def event_payload(tipo: str, severidad: str, detalle: dict, job_id: int | None) -> dict:
    return {"v": VERSION, "id": str(uuid.uuid4()), "tipo": tipo, "severidad": severidad,
            "detalle": detalle, "trabajo_id": job_id, "creado": now_iso()}


def panel_cmd_payload(luz: str, buzzer: str | None, armado_id: str | None) -> dict:
    return {"v": VERSION, "id": str(uuid.uuid4()), "luz": luz, "buzzer": buzzer,
            "armado_id": armado_id}
