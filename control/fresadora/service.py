"""fresadora-control: the only owner of the mill's USB device.

One thread owns the device and runs `step()` about five times a second: read
the status, apply queued MQTT commands, feed the job state machine, push the
next piece of the job, publish what changed. MQTT handlers only enqueue.

Run:  python3 -m fresadora.service          (real mill, on the Pi)
      python3 -m fresadora.service --sim    (simulator, no mill needed)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import queue
import signal
import threading
import time
from pathlib import Path
from typing import Callable, Protocol

import srm20
from fresadora import contract, gcode
from fresadora.contract import topic
from fresadora.journal import Journal
from fresadora.probe import ProbeError, find_surface
from fresadora.states import ARMADO, CORTANDO, FALLA, LISTO, PAUSADO, Conditions, Job

log = logging.getLogger("fresadora")

CHUNK = 4096
REOPEN_S = 2.0
RETRY_S = 1.0               # between attempts of a refused pause/cancel
CANCEL_WAIT_JOB_S = 5.0     # how long a cancel waits for the job bit after bytes were sent
CANCEL_WARN_S = 15.0
MAX_PAYLOAD = 64 * 1024
MAX_JOG_MM = 50.0
SHA_LENGTH = 64


class Bus(Protocol):
    def publish(self, topic: str, payload, qos: int = 1, retain: bool = False) -> None: ...
    def subscribe(self, topic: str, handler: Callable[[str, object], None]) -> None: ...


class Rejected(Exception):
    """A command that will not be carried out; the text is the reason shown to the user."""


def is_sha(value) -> bool:
    return (isinstance(value, str) and len(value) == SHA_LENGTH
            and all(c in "0123456789abcdef" for c in value))


class ControlService:
    def __init__(self, bus: Bus, open_device: Callable[[], object], library_dir: Path,
                 journal: Journal, clock: Callable[[], float] = time.monotonic,
                 poll_s: float = 0.2, upload_dir: Path | None = None,
                 probe: Callable[[], bool] | None = None, probe_offset_mm: float = 0.08,
                 machine_poll_s: float = 0.02, write_timeout_ms: int = 200,
                 on_step: Callable[[], None] | None = None, vibration_alert_g: float = 0.0):
        self.bus = bus
        self.open_device = open_device
        self.library = Path(library_dir)
        self.library.mkdir(parents=True, exist_ok=True)
        self.uploads = Path(upload_dir) if upload_dir else self.library
        self.journal = journal
        self.clock = clock
        self.poll_s = poll_s
        self.probe = probe
        self.probe_offset_mm = probe_offset_mm
        self.machine_poll_s = machine_poll_s
        self.write_timeout_ms = write_timeout_ms
        self.on_step = on_step
        self.simulated = False
        self.vibration_alert_g = vibration_alert_g     # 0 = no alert (not calibrated yet)
        self.vibration_peak = 0.0
        self._next_vibration_alert = 0.0

        self.job = Job()
        self.device = None
        self.machine: srm20.Machine | None = None
        self.status: srm20.Status | None = None
        self.ext: srm20.ExtendedStatus | None = None
        self.homing = False
        self.origin: tuple[int, ...] | None = None
        self.limits: tuple[tuple[int, ...], tuple[int, ...]] | None = None
        self.cancel_pending = False      # a cancel is in progress on the mill
        self._cancel_since = 0.0
        self._cancel_bytes = 0
        self._cancel_seen_job = False
        self._cancel_warned = False
        self._orphan_reported = False
        self._next_try = 0.0             # earliest time for the next pause/cancel attempt
        self._failed_tries = 0

        self.panel_seen_at: float | None = None
        self.panel_cmd: tuple[str, str | None] = ("verde", None)   # last light, armado_id
        self.panel_resend = False

        self.file: dict | None = None    # metadata of the armed / running file
        self.data = b""
        self.offset = 0
        self.sending = False
        self.cut_seconds = 0.0
        self.started_wall: float | None = None

        self.commands: queue.Queue = queue.Queue()
        self.library_jobs: queue.Queue = queue.Queue()
        self.library_thread: threading.Thread | None = None
        self.ids = contract.DuplicateFilter()
        self.stop = threading.Event()
        self._started = False
        self._opened_once = False
        self._next_open = 0.0
        self._last_step: float | None = None
        self._last_machine = None
        self._last_job = None
        self._job_dirty = True
        self._next_progress = 0.0

        bus.subscribe(topic("maquina/cmd"), lambda t, p: self.commands.put(("maquina", p)))
        bus.subscribe(topic("trabajo/cmd"), lambda t, p: self.commands.put(("trabajo", p)))
        bus.subscribe(topic("biblioteca/cmd"), lambda t, p: self.commands.put(("biblioteca", p)))
        bus.subscribe(topic("panel/boton"), lambda t, p: self.commands.put(("boton", p)))
        bus.subscribe(topic("panel/latido"), self._on_heartbeat)
        bus.subscribe(topic("panel/estado"), self._on_panel_status)
        bus.subscribe(topic("panel/vibracion"), self._on_vibration)

    # --- MQTT handlers (any thread: only touch simple attributes or queues) --------

    def _on_heartbeat(self, _topic, _payload) -> None:
        if self.panel_seen_at is None:
            self.panel_resend = True
        self.panel_seen_at = self.clock()

    def _on_vibration(self, _topic, payload) -> None:
        peak = payload.get("pico_g") if isinstance(payload, dict) else None
        if isinstance(peak, (int, float)) and not isinstance(peak, bool):
            self.vibration_peak = max(self.vibration_peak, float(peak))

    def _on_panel_status(self, _topic, payload) -> None:
        if payload == contract.OFFLINE:
            self.panel_seen_at = None       # last will: no need to wait for the timeout
        elif payload == contract.ONLINE:
            self.panel_resend = True        # it just (re)connected and forgot its light

    # --- one poll -------------------------------------------------------------------

    def start(self) -> None:
        self._started = True
        open_job = self.journal.open_job()
        if open_job is not None:
            log.warning("job %s was open when the service started: marking it interrupted", open_job)
            self._run(self.job.interrupted_on_start(open_job))
        self._publish_panel()

    def step(self) -> None:
        if not self._started:
            self.start()
        now = self.clock()
        elapsed = 0.0 if self._last_step is None else now - self._last_step
        self._last_step = now
        if self.machine is None:
            self._try_open(now)
        self._read_status()
        if (self.machine is not None and self.homing and self.status and self.status.idle
                and not self.cancel_pending):
            self._machine_ready()
        if self.job.state == CORTANDO:
            self.cut_seconds += elapsed
        self._drain_commands(now)
        self._tick(now)
        self._supervise(now)
        self._send_chunk()
        self._vibration_alert(now)
        if self.panel_resend:
            self.panel_resend = False
            self._publish_panel()
        self._publish(now)
        if self.library_thread is None:
            self._library_work(block=False)
        if self.on_step:
            self.on_step()

    def run_forever(self) -> None:
        self.library_thread = threading.Thread(target=self._library_loop, daemon=True,
                                               name="biblioteca")
        self.library_thread.start()
        while not self.stop.is_set():
            began = time.monotonic()
            try:
                self.step()
            except Exception:      # keep supervising; the next poll starts clean
                log.exception("step failed")
            self.stop.wait(max(0.0, self.poll_s - (time.monotonic() - began)))
        self._close_device()

    # --- device ---------------------------------------------------------------------

    def _try_open(self, now: float) -> None:
        if now < self._next_open:
            return
        self._next_open = now + REOPEN_S
        try:
            self.device = self.open_device()
            machine = srm20.Machine(self.device)
            machine.poll_interval = self.machine_poll_s
            machine.identify()
        except (OSError, srm20.SRM20Error) as error:
            self._close_device()
            if not self._opened_once:
                self._opened_once = True
                log.warning("mill not available: %s", error)
                self._run(self.job.usb_lost())
            return
        self._opened_once = True
        self.machine = machine
        self.homing = True              # wait for 0x82 before trusting anything
        self.status = self.ext = None
        log.info("mill opened")

    def _close_device(self) -> None:
        if self.device is not None:
            try:
                self.device.close()
            except Exception:
                pass
        self.device = self.machine = None
        self.status = self.ext = None

    def _usb_lost(self, error: Exception) -> None:
        log.error("lost the mill: %s", error)
        self._close_device()
        self.cancel_pending = False
        self._next_open = self.clock() + REOPEN_S
        self._run(self.job.usb_lost())

    def _read_status(self) -> None:
        if self.machine is None:
            return
        try:
            self.status = self.machine.status()
            ext = self.machine.extended_status()
            if ext is not None:
                self.ext = ext
        except OSError as error:
            self._usb_lost(error)
        except srm20.SRM20Error as error:
            log.warning("bad status read: %s", error)

    def _refresh(self) -> None:
        """After talking to the mill: do not act on a status older than the command."""
        if self.machine is None:
            return
        try:
            self.status = self.machine.status()
            self.ext = self.machine.full_extended_status()
        except srm20.SRM20Error as error:
            # a bad read says nothing about the command that came before it
            log.warning("status refresh failed: %s", error)

    def _machine_ready(self) -> None:
        try:
            self.origin = self.machine.work_origin()
            self.limits = self.machine.limits()
        except OSError as error:
            self._usb_lost(error)
            return
        except srm20.SRM20Error as error:
            log.warning("could not read origin/limits yet: %s", error)
            return
        self.homing = False
        log.info("mill ready, origin %s", contract.mm(self.origin))
        self._run(self.job.usb_back())
        self._job_dirty = True

    def _conditions(self) -> Conditions:
        status = self.status
        ready = (self.machine is not None and status is not None and not self.homing
                 and status.idle and not status.waiting and not self.cancel_pending
                 and not status.has(srm20.STATE_SPINDLE | srm20.STATE_SPINDLE_TURNING))
        return Conditions(
            machine_idle=bool(ready),
            cover_closed=status is not None and not status.has(srm20.STATE_COVER_OPEN),
            panel_seen_at=self.panel_seen_at,
            overrides_ok=self._overrides() == (100, 100),
            file_fits=True)     # checked against the origin when arming

    def _overrides(self) -> tuple[int, int] | None:
        if self.ext is None:
            return None
        return self.ext.raw[srm20.EXT_FEED_OVERRIDE], self.ext.raw[srm20.EXT_SPINDLE_OVERRIDE]

    def _reset_overrides(self) -> None:
        feed, spindle = self._overrides() or (None, None)
        if feed != 100:
            self.machine.feed_override(100)
        if spindle != 100:
            self.machine.spindle_override(100)
        if (feed, spindle) != (100, 100):
            self._refresh()

    def _send_chunk(self) -> None:
        if not (self.sending and self.job.state == CORTANDO and self.offset < len(self.data)
                and self.device is not None):
            return
        try:
            # 0 accepted = buffer full or the mill is paused: normal, try again next poll
            self.offset += self.device.write_job(self.data[self.offset:self.offset + CHUNK],
                                                 self.write_timeout_ms)
        except OSError as error:
            self._usb_lost(error)

    def _orphan(self) -> bool:
        """The mill holds a job that is not ours (service restart or USB cable replugged)."""
        return (self.status is not None and self.status.has(srm20.STATE_JOB)
                and not self.job.active)

    def _tick(self, now: float) -> None:
        if self.machine is None or self.status is None:
            return
        self._run(self.job.tick(self._conditions(), self.status.word0,
                                self.sending and self.offset >= len(self.data), now))

    def _try(self, command: Callable[[], None], what: str, now: float) -> bool:
        """Send a pause/cancel/release command; a refusal is retried a second later."""
        try:
            command()
        except srm20.SRM20Error as error:
            self._failed_tries += 1
            self._next_try = now + RETRY_S
            log.warning("%s not accepted (try %d): %s", what, self._failed_tries, error)
            if self._failed_tries == 5:
                self._event("error_maquina", "error", {
                    "accion": what, "mensaje": "la fresadora no confirma la orden; se sigue "
                    "intentando. Usa la tapa o los controles de la máquina."}, self.job.job_id)
            self._refresh()
            return False
        self._refresh()
        return True

    def _supervise(self, now: float) -> None:
        """Make the mill match what we believe, and keep trying until its status shows it.

        A pause or cancel that the mill refused, or that was sent before the job
        bit showed up, must not leave us saying "paused" while it cuts.
        """
        status = self.status
        if self.machine is None or status is None:
            return
        try:
            if self.cancel_pending:
                self._cancel_step(now)
                return
            has_job = status.has(srm20.STATE_JOB)
            orphan = has_job and not self.job.active
            if not orphan:
                self._orphan_reported = False
            waiting_button = self.job.state == ARMADO and self.job.resuming
            if not (has_job and (orphan or waiting_button or self.job.state == PAUSADO)):
                return
            if status.has(srm20.STATE_PAUSED):
                self._failed_tries = 0
                if orphan and not self._orphan_reported:
                    self._orphan_reported = True
                    self._job_dirty = True
                    self._event("trabajo_huerfano", "aviso", {
                        "mensaje": "la fresadora tenía un trabajo sin supervisión; se pausó"}, None)
            elif now >= self._next_try:
                self._try(self.machine.pause, "pausa", now)
        except OSError as error:
            self._usb_lost(error)

    def _start_cancel(self) -> None:
        self.cancel_pending = True
        self._cancel_since = self.clock()
        self._cancel_bytes = self.offset if self.sending else 0
        self._cancel_seen_job = self.status is not None and self.status.has(srm20.STATE_JOB)
        self._cancel_warned = False
        self._next_try = 0.0
        self._failed_tries = 0
        self._job_dirty = True

    def _cancel_step(self, now: float) -> None:
        """VPanel's cancel: 0x0270, 0x0272, then 0x0271 once the mill shows "cancelled"."""
        status = self.status
        if not status.has(srm20.STATE_JOB):
            # bytes were sent but the job bit has not shown up yet: wait for it rather than
            # declare the mill free while it is about to move
            waited = now - self._cancel_since >= CANCEL_WAIT_JOB_S
            if self._cancel_bytes == 0 or self._cancel_seen_job or waited:
                self.cancel_pending = False
                self.panel_resend = True
                self._job_dirty = True
            return
        self._cancel_seen_job = True
        if now - self._cancel_since > CANCEL_WARN_S and not self._cancel_warned:
            self._cancel_warned = True
            self._event("error_maquina", "error", {
                "accion": "cancelar", "mensaje": "la fresadora aún no confirma la cancelación"},
                None)
        if now < self._next_try:
            return
        if status.has(srm20.STATE_CANCELLED):
            if not status.has(srm20.STATE_COVER_OPEN):      # refused while the cover is open
                self._try(self.machine.resume, "liberar", now)
            return
        if not status.has(srm20.STATE_PAUSED) and not self._try(self.machine.pause, "pausa", now):
            return
        self._try(lambda: self.machine.command(srm20.CMD_CANCEL), "cancelar", now)

    # --- actions from the state machine ---------------------------------------------

    def _run(self, actions: list) -> None:
        for index, action in enumerate(actions):
            kind = action[0]
            try:
                if kind == "start_sending":
                    self._reset_overrides()
                    self.offset = 0
                    self.cut_seconds = 0.0
                    self.started_wall = time.time()
                    self.sending = True
                elif kind == "machine_pause":
                    self._next_try = 0.0        # _supervise sends it and checks it took effect
                    self._failed_tries = 0
                elif kind == "machine_resume":
                    if self.machine is None:
                        raise srm20.SRM20Error("la fresadora no está conectada")
                    self.machine.resume()
                    self._refresh()
                elif kind == "machine_cancel":
                    self._start_cancel()
                elif kind == "panel":
                    self.panel_cmd = (action[1], action[3])
                    self._publish_panel(action[2])
                elif kind == "event":
                    self._event(*action[1:])
                elif kind == "state_changed":
                    self._job_dirty = True
            except OSError as error:
                self._usb_lost(error)
                for rest in actions[index + 1:]:        # the record must still be complete
                    if rest[0] == "event":
                        self._event(*rest[1:])
                self._job_dirty = True
                break
            except srm20.SRM20Error as error:
                log.warning("%s failed: %s", kind, error)
                self._event("error_maquina", "error", {"accion": kind, "mensaje": str(error)},
                            self.job.job_id)
                if kind == "machine_resume":
                    # the mill is still paused: say so, and skip the "resumed" event and red light
                    cover = self.status is not None and self.status.has(srm20.STATE_COVER_OPEN)
                    self._run(self.job.resume_refused("tapa" if cover else "maquina"))
                    break
        if not self.job.active and self.job.state != ARMADO:
            self.sending = False
            self.started_wall = None

    def _event(self, tipo: str, severidad: str, detalle: dict, job_id: int | None) -> None:
        detalle = dict(detalle)
        if job_id is not None and self.file and tipo in ("armado", "iniciado", "terminado",
                                                          "cancelado", "falla"):
            detalle.setdefault("archivo_sha256", self.file["sha256"])
            detalle.setdefault("archivo", self.file.get("nombre"))
        if tipo in ("terminado", "cancelado", "falla") and self.started_wall is not None:
            detalle.setdefault("segundos_corte", round(self.cut_seconds, 1))
            detalle.setdefault("bytes_enviados", self.offset)
        payload = contract.event_payload(tipo, severidad, detalle, job_id)
        try:
            self.journal.append(job_id, payload)
        except OSError:
            log.exception("could not write the journal")
        self.bus.publish(topic("trabajo/evento"), payload, qos=1)
        log.info("event %s %s job=%s %s", severidad, tipo, job_id, detalle)

    def _vibration_alert(self, now: float) -> None:
        """Alert only: the threshold is not calibrated, so it never pauses the job."""
        peak, self.vibration_peak = self.vibration_peak, 0.0
        if (self.vibration_alert_g > 0 and peak >= self.vibration_alert_g
                and self.job.state == CORTANDO and now >= self._next_vibration_alert):
            self._next_vibration_alert = now + 30.0
            self._event("vibracion_alta", "aviso",
                        {"pico_g": round(peak, 3), "umbral_g": self.vibration_alert_g},
                        self.job.job_id)

    def _publish_panel(self, buzzer: str | None = None) -> None:
        light, armado_id = self.panel_cmd
        if self.cancel_pending and light == "verde":
            light = "rojo"                  # not green until the mill has really stopped
        self.bus.publish(topic("panel/cmd"), contract.panel_cmd_payload(light, buzzer, armado_id),
                         qos=1)

    # --- publishing -------------------------------------------------------------------

    def _publish(self, now: float) -> None:
        if self.machine is None or self.status is None:
            machine = contract.machine_state_payload(None)
        else:
            machine = contract.machine_state_payload(self.status, self.ext, self.origin, self.limits)
            machine["sonda"] = self.probe is not None
            # "lista" = free for a jog or an arming, not just the mill's idle bits
            machine["lista"] = self._conditions().machine_idle
        if self.simulated:
            machine["simulador"] = True
        if machine != self._last_machine:
            self._last_machine = machine
            self.bus.publish(topic("maquina/estado"), machine, qos=1, retain=True)

        job = self.job
        cond = self._conditions()
        extra = {
            "archivo": self.file if job.job_id is not None else None,
            "panel_en_linea": cond.panel_online(now),
            "condiciones": {
                "maquina_lista": cond.machine_idle,
                "tapa_cerrada": cond.cover_closed,
                "panel_en_linea": cond.panel_online(now),
            },
            "expira_en_s": (max(0, round(job.expires_at - now)) if job.state == ARMADO else None),
            "puede_reanudar": (job.state == PAUSADO and cond.cover_closed
                               and cond.panel_online(now)),
            "maquina_ocupada_sin_trabajo": self._orphan() and not self.cancel_pending,
            "cancelando": self.cancel_pending,
        }
        payload = contract.job_state_payload(job, extra)
        if payload != self._last_job or self._job_dirty:
            self._last_job = payload
            self._job_dirty = False
            self.bus.publish(topic("trabajo/estado"), payload, qos=1, retain=True)

        if job.active and self.file and now >= self._next_progress:
            self._next_progress = now + 1.0
            self.bus.publish(topic("trabajo/progreso"), self.progress(), qos=0)

    def progress(self) -> dict:
        total = len(self.data) or 1
        estimate = (self.file or {}).get("segundos_estimados") or 0.0
        by_bytes = self.offset / total
        by_time = self.cut_seconds / estimate if estimate > 0 else by_bytes
        fraction = max(0.0, min(by_time, by_bytes, 0.99))
        return {
            "v": contract.VERSION,
            "trabajo_id": self.job.job_id,
            "fraccion": round(fraction, 3),
            "transcurrido_s": round(self.cut_seconds, 1),
            "estimado_s": round(estimate, 1),
            "restante_s": round(max(0.0, estimate - self.cut_seconds), 1),
            "bytes_enviados": self.offset,
            "bytes_totales": len(self.data),
            "posicion_mm": contract.mm(self.ext.values) if self.ext else None,
            "aproximado": True,
        }

    # --- commands ---------------------------------------------------------------------

    def _drain_commands(self, now: float) -> None:
        while True:
            try:
                kind, payload = self.commands.get_nowait()
            except queue.Empty:
                return
            if not isinstance(payload, dict):
                log.warning("ignored %s command that is not a JSON object", kind)
                continue
            if kind == "boton":
                button_id = payload.get("id")
                if isinstance(button_id, str) and button_id:
                    self._tick(now)     # expiry and lost conditions come before the press
                    self._run(self.job.button(payload.get("armado_id"), button_id, now))
                continue
            command_id = payload.get("id")
            action = payload.get("accion")
            if not isinstance(command_id, str) or not command_id or not isinstance(action, str):
                self._reject(kind, "comando sin id o sin accion")
                continue
            if self.ids.seen(command_id):
                continue
            try:
                handler = getattr(self, f"_cmd_{kind}_{action}", None)
                if handler is None:
                    raise Rejected(f"acción desconocida: {action}")
                handler(payload, now)
            except Rejected as refusal:
                self._reject(action, str(refusal))
            except srm20.SRM20Error as error:
                self._reject(action, str(error), "error")
                try:
                    self._refresh()
                except (OSError, srm20.SRM20Error):
                    pass
            except OSError as error:
                self._usb_lost(error)
            except Exception as error:      # one bad message must not cost a poll
                log.exception("command %s failed", action)
                try:
                    self._reject(str(action)[:40].encode("ascii", "replace").decode(),
                                 f"error interno: {type(error).__name__}", "error")
                except Exception:
                    log.exception("could not report the failure")

    def _reject(self, command: str, reason: str, severity: str = "aviso") -> None:
        self._event("rechazado", severity, {"comando": command, "motivo": reason},
                    self.job.job_id)

    def _require_free_machine(self) -> None:
        if self.job.state != LISTO:
            raise Rejected(f"hay un trabajo en estado {self.job.state}")
        if self.machine is None or self.status is None:
            raise Rejected("la fresadora no está conectada")
        if self.cancel_pending:
            raise Rejected("se está cancelando un trabajo; espera a que la fresadora se detenga")
        if self.homing or not self.status.idle or self.status.waiting or self.cancel_pending:
            raise Rejected(f"la fresadora no está lista ({self.status.describe()})")

    # machine setup

    def _cmd_maquina_jog(self, payload: dict, now: float) -> None:
        self._require_free_machine()
        axis, distance = payload.get("eje"), payload.get("mm")
        if axis not in ("x", "y", "z") or isinstance(distance, bool) \
                or not isinstance(distance, (int, float)):
            raise Rejected("jog necesita eje x|y|z y mm")
        if not 0 < abs(distance) <= MAX_JOG_MM:
            raise Rejected(f"jog fuera de rango (máximo {MAX_JOG_MM:.0f} mm)")
        _, target = self.machine.plan_jog(axis, float(distance))
        self.machine.move_absolute(target)
        self._refresh()

    def _set_origin(self, axes: str) -> None:
        self._require_free_machine()
        origin = self.machine.origin_here(axes)
        self.machine.set_origin(origin)
        self.origin = origin
        self._refresh()
        self._event("origen_fijado", "info", {"ejes": axes, "origen_mm": contract.mm(origin)}, None)

    def _cmd_maquina_origen_xy(self, payload: dict, now: float) -> None:
        self._set_origin("xy")

    def _cmd_maquina_origen_z(self, payload: dict, now: float) -> None:
        self._set_origin("z")

    def _cmd_maquina_ir_origen(self, payload: dict, now: float) -> None:
        self._require_free_machine()
        axes = payload.get("ejes")
        if axes not in ("xy", "z"):
            raise Rejected("ir_origen necesita ejes xy|z")
        self.machine.move_to_origin(srm20.ORIGIN_XY if axes == "xy" else srm20.ORIGIN_Z)
        self._refresh()

    def _cmd_maquina_view(self, payload: dict, now: float) -> None:
        self._require_free_machine()
        self.machine.view()
        self._refresh()

    def _cmd_maquina_override(self, payload: dict, now: float) -> None:
        """Feed / spindle override while a job is on the mill (reset to 100 % before the next)."""
        if not self.job.active or self.machine is None:
            raise Rejected("los ajustes de avance y husillo sólo se cambian durante un trabajo")
        values = {}
        for name, (low, high) in (("avance", srm20.FEED_OVERRIDE_RANGE),
                                  ("husillo", srm20.SPINDLE_OVERRIDE_RANGE)):
            value = payload.get(name)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise Rejected(f"{name} debe ser un entero de {low} a {high} %")
            if name == "avance" and value % 10:
                raise Rejected("avance debe ir en pasos de 10 %")
            values[name] = value
        if not values:
            raise Rejected("override necesita avance o husillo")
        if "avance" in values:
            self.machine.command(srm20.CMD_FEED_OVERRIDE, bytes((values["avance"],)))
        if "husillo" in values:
            self.machine.command(srm20.CMD_SPINDLE_OVERRIDE, bytes((values["husillo"],)))
        self._refresh()
        self._event("override", "info", values, self.job.job_id)

    def _cmd_maquina_sondear(self, payload: dict, now: float) -> None:
        self._require_free_machine()
        if self.probe is None:
            raise Rejected("no hay sonda configurada (PROBE_GPIO)")
        if self.status.has(srm20.STATE_SPINDLE | srm20.STATE_SPINDLE_TURNING):
            raise Rejected("el husillo está encendido")
        machine = self.machine
        low, _ = self.limits or machine.limits()
        position = list(machine.position())

        def move_z(target: int) -> None:
            if target < low[2]:
                raise ProbeError("la sonda llegó al límite inferior de Z")
            position[2] = target
            machine.move_absolute(tuple(position))
            machine.wait_idle(30)

        try:
            surface = find_surface(move_z, lambda: position[2], self.probe)
        except ProbeError as error:
            self._refresh()
            self._event("z0_fallido", "aviso", {"mensaje": str(error)}, None)
            return
        offset = round(self.probe_offset_mm * 1000)
        origin = list(machine.work_origin())
        origin[2] = surface + offset
        machine.set_origin(tuple(origin))
        self.origin = tuple(origin)
        self._refresh()
        self._event("z0_medido", "info", {"z0_mm": origin[2] / 1000, "contacto_mm": surface / 1000,
                                          "offset_mm": self.probe_offset_mm}, None)

    # jobs

    def _library_file(self, sha: str) -> tuple[Path, dict]:
        if not is_sha(sha):
            raise Rejected("archivo_sha256 inválido")
        path = self.library / f"{sha}.nc"
        if not path.is_file():
            raise Rejected("el archivo no está en la biblioteca")
        meta = {"sha256": sha, "nombre": None}
        try:
            meta.update(json.loads((self.library / f"{sha}.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        return path, meta

    def _cmd_trabajo_armar(self, payload: dict, now: float) -> None:
        path, meta = self._library_file(payload.get("archivo_sha256"))
        cond = self._conditions()
        checked = None
        if self.job.state == LISTO and cond.machine_idle:
            checked = gcode.check(path.read_bytes())
            if not checked.ok:
                raise Rejected(f"archivo inválido: {checked.reason}")
            self._reset_overrides()
            self.origin = self.machine.work_origin()
            self.limits = self.machine.limits()
            self._refresh()
            cond = self._conditions()
            problem = gcode.out_of_travel(checked, self.origin, *self.limits)
            if problem:
                cond.file_fits = False
                self._event("rechazado", "aviso", {
                    "comando": "armar", "motivo": "no_cabe_desde_el_origen",
                    "explicacion": problem, "archivo": meta.get("nombre")}, None)
                return
        actions = self.job.arm(self.journal.next_id(), cond, now)
        if self.job.state == ARMADO and checked is not None:
            meta["segundos_estimados"] = round(checked.seconds, 1)
            self.file = meta
            self.data = checked.text.encode("ascii")
            self.offset = 0
            self.sending = False
            self.cut_seconds = 0.0
        self._run(actions)

    def _cmd_trabajo_pausar(self, payload: dict, now: float) -> None:
        self._run(self.job.pause("usuario"))

    def _cmd_trabajo_reanudar(self, payload: dict, now: float) -> None:
        self._run(self.job.resume(self._conditions(), now))

    def _cmd_trabajo_cancelar(self, payload: dict, now: float) -> None:
        if self._orphan() and not self.cancel_pending:
            # a job left on the mill by a restart: clear it without a job of ours
            self._start_cancel()
            self._event("maquina_liberada", "aviso", {}, None)
            return
        self._run(self.job.cancel())

    def _cmd_trabajo_reenviar_diario(self, payload: dict, now: float) -> None:
        count = payload.get("trabajos", 5)
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 100:
            raise Rejected("trabajos debe ser un entero de 1 a 100")
        from fresadora.journal import MACHINE
        for event in self.journal.events(MACHINE)[-50:]:
            self.bus.publish(topic("trabajo/evento"), event, qos=1)
        for job_id in self.journal.job_ids()[-count:]:
            for event in self.journal.events(job_id):
                self.bus.publish(topic("trabajo/evento"), event, qos=1)

    # library (slow work: runs in its own thread when the service runs for real)

    def _cmd_biblioteca_validar(self, payload: dict, now: float) -> None:
        self.library_jobs.put(payload)

    def _cmd_biblioteca_borrar(self, payload: dict, now: float) -> None:
        sha = payload.get("sha256")
        if not is_sha(sha):
            raise Rejected("sha256 inválido")
        if self.job.job_id is not None and self.file and self.file.get("sha256") == sha:
            raise Rejected("el archivo está en uso")
        for suffix in (".nc", ".png", ".json"):
            (self.library / f"{sha}{suffix}").unlink(missing_ok=True)
        self.bus.publish(topic("biblioteca/evento"), {
            "v": contract.VERSION, "id": payload["id"], "accion": "borrar", "ok": True,
            "sha256": sha}, qos=1)

    def _library_loop(self) -> None:
        while not self.stop.is_set():
            self._library_work(block=True)

    def _library_work(self, block: bool) -> None:
        try:
            payload = self.library_jobs.get(timeout=0.5) if block else self.library_jobs.get_nowait()
        except queue.Empty:
            return
        try:
            reply = self.validate(payload)
        except Exception as error:      # never let a bad upload kill the worker
            log.exception("validation failed")
            reply = {"ok": False, "motivo": f"error interno: {error}"}
        try:
            reply.update({"v": contract.VERSION, "id": payload.get("id"), "accion": "validar",
                          "nombre": payload.get("nombre"), "sha256": payload.get("sha256")})
            self.bus.publish(topic("biblioteca/evento"), reply, qos=1)
        except Exception:
            log.exception("could not publish the validation result")

    def validate(self, payload: dict) -> dict:
        """Check an uploaded file and, if it is valid, add it to the library."""
        sha, route = payload.get("sha256"), payload.get("ruta")
        if not is_sha(sha) or not isinstance(route, str):
            return {"ok": False, "motivo": "faltan ruta o sha256"}
        source = Path(route).resolve()
        allowed = (self.uploads.resolve(), self.library.resolve())
        if not any(source.parent == folder for folder in allowed):
            return {"ok": False, "motivo": "ruta fuera de la carpeta de subidas"}
        try:
            if source.stat().st_size > gcode.MAX_BYTES:
                source.unlink(missing_ok=True)
                return {"ok": False, "motivo": "archivo demasiado grande"}
            data = source.read_bytes()
        except OSError:
            return {"ok": False, "motivo": "no se pudo leer el archivo subido"}
        try:
            if hashlib.sha256(data).hexdigest() != sha:
                return {"ok": False, "motivo": "el sha256 no coincide con el archivo"}
            checked = gcode.check(data)
            if not checked.ok:
                return {"ok": False, "motivo": checked.reason, "bytes": len(data)}
            meta = {
                "nombre": str(payload.get("nombre") or source.name)[:255],
                "bytes": len(data),
                "segundos_estimados": round(checked.seconds, 1),
                "min_mm": list(checked.min_mm),
                "max_mm": list(checked.max_mm),
                "lineas": checked.lines,
                "husillo": checked.spindle,
                "corte_mm": round(checked.cut_mm, 1),
            }
            try:
                gcode.render_preview(checked.text, self.library / f"{sha}.png")
                meta["vista_previa"] = f"{sha}.png"
            except Exception as error:      # a preview is nice to have, not a reason to refuse
                log.warning("no preview for %s: %s", sha, error)
                meta["vista_previa"] = None
            (self.library / f"{sha}.nc").write_bytes(checked.text.encode("ascii"))
            (self.library / f"{sha}.json").write_text(json.dumps(meta, ensure_ascii=False),
                                                      encoding="utf-8")
            for name in (f"{sha}.nc", f"{sha}.png", f"{sha}.json"):
                try:
                    os.chmod(self.library / name, 0o664)
                except OSError:
                    pass
            return {"ok": True, "motivo": "", **meta}
        finally:
            if source.parent == self.uploads.resolve() and source.parent != self.library.resolve():
                source.unlink(missing_ok=True)


# --- MQTT ----------------------------------------------------------------------------

class PahoBus:
    def __init__(self, host: str, port: int, user: str | None, password: str | None,
                 client_id: str = "fresadora-control", will_topic: str | None = None):
        import paho.mqtt.client as mqtt
        self.handlers: dict[str, Callable] = {}
        self.will_topic = will_topic
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        if user:
            self.client.username_pw_set(user, password)
        if will_topic:
            self.client.will_set(will_topic, contract.OFFLINE, qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(1, 10)
        self.client.connect_async(host, port, keepalive=15)
        self.client.loop_start()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            log.error("MQTT connection refused: %s", reason_code)
            return
        log.info("MQTT connected")
        for name in self.handlers:
            client.subscribe(name, qos=1)
        if self.will_topic:
            client.publish(self.will_topic, contract.ONLINE, qos=1, retain=True)

    def _on_message(self, client, userdata, message):
        handler = self.handlers.get(message.topic)
        # Only the panel's status is meant to be retained; a retained heartbeat,
        # button or command would be replayed at every reconnect.
        if handler is None or (message.retain and not message.topic.endswith("/panel/estado")):
            return
        if len(message.payload) > MAX_PAYLOAD:
            log.warning("ignored oversized message on %s", message.topic)
            return
        text = message.payload.decode("utf-8", "replace")
        try:
            payload = json.loads(text)
        except (ValueError, RecursionError):
            payload = text
        try:
            handler(message.topic, payload)
        except Exception:
            log.exception("handler for %s failed", message.topic)

    def publish(self, topic: str, payload, qos: int = 1, retain: bool = False) -> None:
        if not isinstance(payload, (str, bytes)):
            payload = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        self.client.publish(topic, payload, qos=qos, retain=retain)

    def subscribe(self, topic: str, handler: Callable[[str, object], None]) -> None:
        self.handlers[topic] = handler
        if self.client.is_connected():
            self.client.subscribe(topic, qos=1)

    def close(self) -> None:
        if self.will_topic:
            self.client.publish(self.will_topic, contract.OFFLINE, qos=1, retain=True) \
                .wait_for_publish(2)
        self.client.loop_stop()
        self.client.disconnect()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="fresadora-control service")
    parser.add_argument("--sim", action="store_true", help="use the simulator instead of the mill")
    args = parser.parse_args(argv)
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    env = os.environ
    library = Path(env.get("LIBRARY_DIR", "/var/lib/fresadora/trabajos"))
    journal = Journal(Path(env.get("JOURNAL_DIR", "/var/lib/fresadora/diario")))
    uploads = Path(env.get("UPLOAD_DIR", "/var/lib/fresadora/subidas"))
    bus = PahoBus(env.get("MQTT_HOST", "localhost"), int(env.get("MQTT_PORT", "1883")),
                  env.get("MQTT_USER"), env.get("MQTT_PASS"),
                  will_topic=topic("servicio/control"))
    probe = None
    on_step = None
    if args.sim:
        from sim import HOME, SimMachine
        sim = SimMachine(position=HOME, origin=(60000, 40000, -30000, 0, 0, 0), realtime=True)
        sim.homing_ticks = 15
        open_device = lambda: (sim._check_plugged(), sim)[1]
        events: queue.Queue = queue.Queue()
        bus.subscribe(topic("sim/cmd"), lambda t, p: events.put(p))
        actions = {"abrir_tapa": sim.open_cover, "cerrar_tapa": sim.close_cover,
                   "desconectar": sim.unplug, "reconectar": sim.replug}
        contact = {"z": None}

        def on_step():
            while not events.empty():
                payload = events.get()
                name = payload.get("accion") if isinstance(payload, dict) else None
                if name == "superficie":       # fake copper surface for the probe, machine mm
                    contact["z"] = round(float(payload.get("z_mm", -40)) * 1000)
                elif name in actions:
                    actions[name]()
            sim.tick(poll_s)

        probe = lambda: contact["z"] is not None and sim.position[2] <= contact["z"]
        log.warning("SIMULATOR mode: no mill will move")
    else:
        from usb_linux import open_srm20
        open_device = open_srm20
        if env.get("PROBE_GPIO"):
            from gpiozero import Button
            button = Button(int(env["PROBE_GPIO"]), pull_up=True)
            probe = lambda: button.is_pressed
    poll_s = float(env.get("POLL_S", "0.2"))
    service = ControlService(bus, open_device, library, journal, upload_dir=uploads,
                             poll_s=poll_s, probe=probe,
                             probe_offset_mm=float(env.get("PROBE_OFFSET_MM", "0.08")),
                             on_step=on_step,
                             vibration_alert_g=float(env.get("VIBRATION_ALERT_G", "0") or 0))
    service.simulated = args.sim
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: service.stop.set())
    try:
        service.run_forever()
    finally:
        bus.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
