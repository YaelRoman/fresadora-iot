"""Job state machine (spec section 5.2). Pure: no I/O, the time is always passed in.

Every method returns a list of actions for the service to carry out:

  ("start_sending",)                       start writing the job to the mill
  ("machine_pause",) ("machine_resume",) ("machine_cancel",)
  ("panel", luz, buzzer, armado_id)        light/buzzer/arming for the ESP32 panel
  ("event", tipo, severidad, detalle, trabajo_id)
  ("state_changed",)                       publish the job state again
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

LISTO, ARMADO, CORTANDO, PAUSADO, FALLA = "LISTO", "ARMADO", "CORTANDO", "PAUSADO", "FALLA"

ARM_TIMEOUT_S = 60.0
PANEL_TIMEOUT_S = 3.0
END_WITHOUT_JOB_BIT_S = 5.0     # tiny jobs can finish between two polls
RESUME_SETTLE_S = 2.0           # after a resume the paused bit may linger for a moment

STATE_JOB = 0x01
STATE_READY = 0x02
STATE_PAUSED = 0x20
STATE_IDLE = 0x80
STATE_MOVING = 0x800
STATE_TRAVEL = 0x400            # set with STATE_MOVING while the head travels (pause lift, resume return)

LIGHTS = {LISTO: "verde", ARMADO: "ambar", CORTANDO: "rojo", PAUSADO: "ambar",
          FALLA: "rojo_parpadeo"}


def machine_idle(word: int) -> bool:
    return (word & STATE_READY and word & STATE_IDLE
            and not word & (STATE_JOB | STATE_MOVING | STATE_PAUSED)) and True or False


@dataclass
class Conditions:
    machine_idle: bool
    cover_closed: bool
    panel_seen_at: float | None
    overrides_ok: bool
    file_fits: bool

    def panel_online(self, now: float) -> bool:
        return self.panel_seen_at is not None and now - self.panel_seen_at < PANEL_TIMEOUT_S

    def missing(self, now: float) -> str | None:
        """Name of the first arming condition that is not met."""
        if not self.machine_idle:
            return "maquina_no_lista"
        if not self.cover_closed:
            return "tapa_abierta"
        if not self.panel_online(now):
            return "panel_fuera_de_linea"
        if not self.overrides_ok:
            return "overrides_no_100"
        if not self.file_fits:
            return "no_cabe_desde_el_origen"
        return None


class Job:
    def __init__(self):
        self.state = LISTO
        self.job_id: int | None = None
        self.armado_id: str | None = None
        self.reason: str | None = None
        self.resuming = False
        self.armed_at: float | None = None
        self._buttons: list[str] = []
        self._seen_job_bit = False
        self._sent_at: float | None = None
        self._resumed_at: float | None = None

    # --- helpers ---------------------------------------------------------------

    def _event(self, tipo: str, severidad: str = "info", **detalle):
        return ("event", tipo, severidad, detalle, self.job_id)

    def _panel(self, buzzer: str | None = None):
        return ("panel", LIGHTS[self.state], buzzer, self.armado_id)

    def _go(self, state: str, reason: str | None = None):
        self.state = state
        self.reason = reason
        if state != ARMADO:
            self.armado_id = None
            self.armed_at = None
        if state in (LISTO, FALLA):
            self.resuming = False

    def _finish(self, actions: list, buzzer: str | None = None) -> list:
        """Leave the job: back to LISTO with nothing attached."""
        self._go(LISTO)
        actions += [self._panel(buzzer), ("state_changed",)]
        self.job_id = None
        return actions

    @property
    def expires_at(self) -> float | None:
        return None if self.armed_at is None else self.armed_at + ARM_TIMEOUT_S

    @property
    def active(self) -> bool:
        """A job is on the machine (cutting, paused, or waiting for the resume button)."""
        return self.state in (CORTANDO, PAUSADO) or (self.state == ARMADO and self.resuming)

    # --- commands ----------------------------------------------------------------

    def arm(self, job_id: int, cond: Conditions, now: float) -> list:
        if self.state != LISTO:
            return [("event", "rechazado", "aviso",
                     {"comando": "armar", "motivo": "ya_hay_trabajo", "estado": self.state},
                     self.job_id)]
        missing = cond.missing(now)
        if missing:
            return [("event", "rechazado", "aviso", {"comando": "armar", "motivo": missing}, None)]
        self.job_id = job_id
        self.resuming = False
        self._seen_job_bit = False
        self._sent_at = None
        self._resumed_at = None
        self._go(ARMADO)
        self.armado_id = uuid.uuid4().hex
        self.armed_at = now
        return [self._event("armado", expira_s=ARM_TIMEOUT_S), self._panel("armado"),
                ("state_changed",)]

    def button(self, armado_id: str | None, button_id: str, now: float) -> list:
        if button_id in self._buttons:
            return []                       # QoS 1 redelivery or a bouncing press
        self._buttons.append(button_id)
        del self._buttons[:-64]
        if self.state != ARMADO or not armado_id or armado_id != self.armado_id:
            return [self._event("boton_ignorado", estado=self.state)]
        if now - self.armed_at >= ARM_TIMEOUT_S:
            return [self._event("boton_ignorado", estado=self.state, motivo="armado_expirado")]
        if self.resuming:
            self.resuming = False
            self._resumed_at = now
            self._go(CORTANDO)
            return [("machine_resume",), self._event("reanudado"), self._panel(),
                    ("state_changed",)]
        self._go(CORTANDO)
        return [("start_sending",), self._event("iniciado"), self._panel(), ("state_changed",)]

    def pause(self, reason: str = "usuario") -> list:
        if self.state != CORTANDO:
            return [self._event("rechazado", "aviso", comando="pausar", motivo="no_esta_cortando")]
        return self._pause(reason)

    def _pause(self, reason: str) -> list:
        self._go(PAUSADO, reason)
        # the cover pauses the mill itself; "maquina" = the mill already reports a pause
        actions = [] if reason in ("tapa", "maquina") else [("machine_pause",)]
        severity = "info" if reason == "usuario" else "aviso"
        return actions + [self._event("pausado", severity, motivo=reason), self._panel("pausa"),
                          ("state_changed",)]

    def resume(self, cond: Conditions, now: float) -> list:
        if self.state != PAUSADO:
            return [self._event("rechazado", "aviso", comando="reanudar", motivo="no_esta_en_pausa")]
        if not cond.cover_closed:
            return [self._event("rechazado", "aviso", comando="reanudar", motivo="tapa_abierta")]
        if not cond.panel_online(now):
            return [self._event("rechazado", "aviso", comando="reanudar",
                                motivo="panel_fuera_de_linea")]
        paused_by = self.reason
        self._go(ARMADO, paused_by)
        self.resuming = True
        self.armado_id = uuid.uuid4().hex
        self.armed_at = now
        return [self._event("rearmado", expira_s=ARM_TIMEOUT_S), self._panel("armado"),
                ("state_changed",)]

    def resume_refused(self, reason: str) -> list:
        """The mill refused the resume command (e.g. the cover opened again)."""
        if self.state != CORTANDO:
            return []
        self._go(PAUSADO, reason)
        return [self._event("pausado", "aviso", motivo=reason), self._panel("pausa"),
                ("state_changed",)]

    def cancel(self) -> list:
        if self.active:
            actions = [("machine_cancel",), self._event("cancelado", "aviso")]
            return self._finish(actions)
        if self.state == ARMADO:
            return self._finish([self._event("desarmado", motivo="usuario")])
        return [self._event("rechazado", "aviso", comando="cancelar", motivo="sin_trabajo")]

    # --- polling -------------------------------------------------------------------

    def tick(self, cond: Conditions, machine_state: int, all_bytes_sent: bool, now: float) -> list:
        if self.state == ARMADO:
            expired = now - self.armed_at >= ARM_TIMEOUT_S
            if self.resuming:
                lost = ("tiempo_agotado" if expired else
                        "tapa" if not cond.cover_closed else
                        "panel" if not cond.panel_online(now) else None)
                if lost:
                    self.resuming = False
                    self._go(PAUSADO, self.reason if lost == "tiempo_agotado" else lost)
                    return [self._event("rearmado_cancelado", "aviso", motivo=lost),
                            self._panel(), ("state_changed",)]
                return []
            if expired:
                return self._finish([self._event("armado_expirado", "aviso")])
            missing = cond.missing(now)
            if missing:
                return self._finish([self._event("desarmado", "aviso", motivo=missing)])
            return []
        if self.state == CORTANDO:
            if machine_state & STATE_JOB:
                self._seen_job_bit = True
            if not cond.cover_closed:
                return self._pause("tapa")
            if not cond.panel_online(now):
                return self._pause("panel")
            settled = self._resumed_at is None or now - self._resumed_at >= RESUME_SETTLE_S
            # After a resume the real mill keeps the paused bit while it lowers Z again and
            # spins up (seen: 0xda3, more than 5 s). Paused *and moving* is "returning to the
            # cut", not a pause.
            returning = machine_state & (STATE_MOVING | STATE_TRAVEL)
            if (machine_state & STATE_PAUSED and machine_state & STATE_JOB and settled
                    and not returning):
                # e.g. the cover was opened and closed between two polls: the mill
                # stays paused, and resuming takes the button like any other pause
                return self._pause("maquina")
            if all_bytes_sent:
                if self._sent_at is None:
                    self._sent_at = now
                waited = now - self._sent_at >= END_WITHOUT_JOB_BIT_S
                if machine_idle(machine_state) and (self._seen_job_bit or waited):
                    return self._finish([self._event("terminado")], "fin")
        return []

    # --- device ----------------------------------------------------------------------

    def usb_lost(self) -> list:
        if self.state == FALLA:
            return []
        actions = []
        if self.active:
            actions.append(self._event("falla", "error", motivo="usb"))
        elif self.state == ARMADO:
            actions.append(self._event("desarmado", "aviso", motivo="usb"))
        else:
            actions.append(("event", "maquina_desconectada", "error", {}, None))
        self._go(FALLA, "usb")
        actions += [self._panel(), ("state_changed",)]
        self.job_id = None
        return actions

    def usb_back(self) -> list:
        if self.state != FALLA:
            return []
        self._go(LISTO)
        return [("event", "maquina_reconectada", "info", {}, None), self._panel(),
                ("state_changed",)]

    def interrupted_on_start(self, job_id: int) -> list:
        """The service restarted while this job was open: it is over, never resumed."""
        return [("event", "interrumpido", "error", {"motivo": "reinicio_del_servicio"}, job_id),
                ("state_changed",)]
