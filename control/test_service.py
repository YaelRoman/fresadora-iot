import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import srm20
from fresadora import contract
from fresadora.contract import topic
from fresadora.journal import Journal
from fresadora.service import ControlService
from sim import SimMachine

JOBS = Path(__file__).resolve().parent.parent / "jobs"
AIR = (JOBS / "air-test.nc").read_bytes()
from fresadora import gcode
AIR_SENT = gcode.check(AIR).text.encode()       # what the mill receives: canonical spelling
BIG = b"G21\r\nG90\r\nG54\r\nG0 Z10\r\n" + b"G1 X20 Y0 F300\r\nG1 X0 Y0\r\n" * 900 + b"M30\r\n"


class FakeBus:
    def __init__(self):
        self.handlers = {}
        self.sent = []

    def publish(self, topic, payload, qos=1, retain=False):
        self.sent.append((topic, payload, qos, retain))

    def subscribe(self, topic, handler):
        self.handlers[topic] = handler

    def inject(self, name, payload):
        self.handlers[topic(name)](topic(name), payload)

    def on(self, name):
        return [p for t, p, _, _ in self.sent if t == topic(name)]

    def events(self, tipo=None):
        return [p for p in self.on("trabajo/evento") if tipo is None or p["tipo"] == tipo]

    def last(self, name):
        return self.on(name)[-1]


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class ServiceCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sim = SimMachine(position=(50000, 50000, -20000, 0, 0, 0),
                              origin=(50000, 50000, -30000, 0, 0, 0))
        self.bus = FakeBus()
        self.clock = Clock()
        self.journal = Journal(self.root / "diario")
        self.heartbeat = True
        self.counter = 0
        self.service = self.make_service()

    def make_service(self, **kwargs):
        return ControlService(self.bus, lambda: (self.sim._check_plugged(), self.sim)[1],
                              self.root / "trabajos", self.journal, clock=self.clock,
                              upload_dir=self.root / "subidas", machine_poll_s=0, **kwargs)

    # --- helpers ---

    def run_steps(self, count=1, until=None):
        for _ in range(count):
            self.clock.now += 0.2
            if self.heartbeat:
                self.bus.inject("panel/latido", {"v": 1, "seq": 1})
            self.service.step()
            self.sim.tick()
            if until and until():
                return
        if until:
            self.fail(f"condition not reached; job state {self.service.job.state}, "
                      f"mill 0x{self.sim.state:x}")

    def cmd(self, group, accion, **fields):
        self.counter += 1
        payload = {"v": 1, "id": f"c-{self.counter}", "accion": accion, **fields}
        self.bus.inject(f"{group}/cmd", payload)
        return payload

    def upload(self, data=AIR, name="air-test.nc"):
        (self.root / "subidas").mkdir(exist_ok=True)
        path = self.root / "subidas" / name
        path.write_bytes(data)
        sha = hashlib.sha256(data).hexdigest()
        self.cmd("biblioteca", "validar", ruta=str(path), sha256=sha, nombre=name)
        self.run_steps(2)
        return sha, self.bus.last("biblioteca/evento")

    def press(self):
        self.counter += 1
        armado_id = self.bus.last("panel/cmd")["armado_id"]
        self.bus.inject("panel/boton", {"v": 1, "id": f"b-{self.counter}", "armado_id": armado_id})

    def start_job(self, data=AIR):
        self.run_steps(3)
        sha, reply = self.upload(data)
        self.assertTrue(reply["ok"], reply)
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        self.assertEqual(self.state, "ARMADO", self.bus.events()[-1:])
        self.press()
        self.run_steps(2)
        self.assertEqual(self.state, "CORTANDO")
        return sha

    @property
    def state(self):
        return self.service.job.state

    def sent_to_mill(self, command):
        return [c for c, _ in self.sim.sets].count(command)


class JobTests(ServiceCase):
    def test_full_air_job(self):
        self.run_steps(3)
        sha, reply = self.upload()
        self.assertTrue(reply["ok"])
        self.assertTrue(25 <= reply["segundos_estimados"] <= 45)
        self.assertTrue((self.root / "trabajos" / f"{sha}.png").is_file())
        self.assertFalse((self.root / "subidas" / "air-test.nc").exists())
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        self.assertEqual(self.state, "ARMADO")
        panel = self.bus.last("panel/cmd")
        self.assertEqual((panel["luz"], panel["buzzer"]), ("ambar", "armado"))
        self.assertEqual(self.sim.job_writes, 0)             # nothing moves before the button
        self.press()
        self.run_steps(100, until=lambda: self.state == "LISTO")
        self.assertEqual(self.sim.state, 0x82)
        self.assertEqual(self.sim.consumed, len(AIR_SENT))
        kinds = [e["tipo"] for e in self.bus.events()]
        self.assertEqual(kinds, ["armado", "iniciado", "terminado"])
        job_id = self.bus.events("iniciado")[0]["trabajo_id"]
        self.assertEqual(self.bus.events("iniciado")[0]["detalle"]["archivo_sha256"], sha)
        self.assertIsNone(self.journal.open_job())
        self.assertEqual([e["tipo"] for e in self.journal.events(job_id)], kinds)
        self.assertEqual((self.bus.last("panel/cmd")["luz"], self.bus.last("panel/cmd")["buzzer"]),
                         ("verde", "fin"))
        self.assertEqual(self.bus.last("trabajo/estado")["estado"], "LISTO")
        self.assertTrue(self.bus.on("trabajo/progreso"))
        self.assertNotIn(0x3004, [c for c, _ in self.sim.sets])  # never the spindle command

    def test_states_are_published_retained(self):
        self.run_steps(3)
        topics = {t: retain for t, _, _, retain in self.bus.sent}
        self.assertTrue(topics[topic("maquina/estado")])
        self.assertTrue(topics[topic("trabajo/estado")])
        self.assertFalse(topics[topic("panel/cmd")])
        machine = self.bus.last("maquina/estado")
        self.assertEqual(machine["posicion_mm"], [50.0, 50.0, -20.0])
        self.assertEqual(machine["posicion_trabajo_mm"], [0.0, 0.0, 10.0])
        self.assertEqual(machine["tapa"], "cerrada")

    def test_overrides_reset_before_job(self):
        self.sim.feed_override, self.sim.override = 200, 16
        self.start_job()
        sets = [c for c, _ in self.sim.sets]
        self.assertIn((0x0258, bytes((100,))), self.sim.sets)
        self.assertIn((0x3006, bytes((100,))), self.sim.sets)
        self.assertEqual((self.sim.feed_override, self.sim.override), (100, 100))
        self.assertGreater(self.sim.job_writes, 0)
        self.assertTrue(sets)

    def test_paused_machine_stalls_writes_without_failing(self):
        self.start_job(BIG)
        self.run_steps(5)
        self.sim.open_cover()
        self.run_steps(50)
        self.assertEqual((self.state, self.service.job.reason), ("PAUSADO", "tapa"))
        self.assertEqual(self.bus.events("falla"), [])
        self.assertEqual(self.sent_to_mill(0x0270), 0)       # the mill paused itself
        self.cmd("trabajo", "reanudar")
        self.run_steps(2)
        self.assertEqual(self.state, "PAUSADO")              # cover still open
        self.sim.close_cover()
        self.run_steps(2)
        self.assertTrue(self.bus.last("trabajo/estado")["puede_reanudar"])
        self.cmd("trabajo", "reanudar")
        self.run_steps(2)
        self.assertEqual(self.state, "ARMADO")
        self.assertEqual(self.sent_to_mill(0x0271), 0)       # needs the button again
        self.press()
        self.run_steps(1200, until=lambda: self.state == "LISTO")
        self.assertEqual(self.sent_to_mill(0x0271), 1)
        self.assertEqual(self.sim.consumed, len(self.service.data))
        self.assertEqual([e["tipo"] for e in self.bus.events()][-3:],
                         ["rearmado", "reanudado", "terminado"])

    def test_full_buffer_is_not_a_failure(self):
        self.sim.consume_rate = 0
        self.start_job(BIG)
        self.run_steps(30)
        self.assertEqual(self.state, "CORTANDO")
        self.assertEqual(self.service.offset, self.sim.buffer_limit)
        self.sim.consume_rate = 512
        self.run_steps(300, until=lambda: self.state == "LISTO")
        self.assertEqual(self.sim.consumed, len(self.service.data))

    def test_panel_heartbeat_loss_pauses(self):
        self.start_job(BIG)
        self.heartbeat = False
        self.run_steps(14)                                   # 2.8 s without a heartbeat
        self.assertEqual(self.state, "CORTANDO")
        self.run_steps(2)
        self.assertEqual((self.state, self.service.job.reason), ("PAUSADO", "panel"))
        self.assertEqual(self.sent_to_mill(0x0270), 1)
        self.cmd("trabajo", "reanudar")
        self.run_steps(2)
        self.assertEqual(self.state, "PAUSADO")              # panel still offline
        self.assertEqual(self.bus.events("rechazado")[-1]["detalle"]["motivo"],
                         "panel_fuera_de_linea")

    def test_panel_last_will_pauses_at_once(self):
        self.start_job(BIG)
        self.heartbeat = False
        self.bus.inject("panel/estado", "desconectado")
        self.run_steps(1)
        self.assertEqual((self.state, self.service.job.reason), ("PAUSADO", "panel"))

    def test_panel_gets_its_light_again_when_it_reconnects(self):
        self.start_job(BIG)
        before = len(self.bus.on("panel/cmd"))
        self.bus.inject("panel/estado", "en_linea")
        self.run_steps(1)
        again = self.bus.on("panel/cmd")[before:]
        self.assertEqual([(p["luz"], p["buzzer"]) for p in again], [("rojo", None)])

    def test_duplicate_command_id_applied_once(self):
        self.start_job(BIG)
        payload = self.cmd("trabajo", "pausar")
        self.bus.inject("trabajo/cmd", dict(payload))
        self.run_steps(3)
        self.assertEqual(self.state, "PAUSADO")
        self.assertEqual(self.sent_to_mill(0x0270), 1)
        self.assertEqual(len(self.bus.events("pausado")), 1)
        self.assertEqual(self.bus.events("rechazado"), [])

    def test_duplicate_button_starts_once(self):
        self.run_steps(3)
        sha, _ = self.upload()
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        armado_id = self.bus.last("panel/cmd")["armado_id"]
        for _ in range(2):                                   # QoS 1 redelivery
            self.bus.inject("panel/boton", {"v": 1, "id": "b-x-1", "armado_id": armado_id})
        self.run_steps(2)
        self.assertEqual(len(self.bus.events("iniciado")), 1)

    def test_button_without_arming_does_nothing(self):
        self.run_steps(3)
        self.bus.inject("panel/boton", {"v": 1, "id": "b-1", "armado_id": None})
        self.bus.inject("panel/boton", {"v": 1, "id": "b-2", "armado_id": "viejo"})
        self.run_steps(3)
        self.assertEqual(self.state, "LISTO")
        self.assertEqual(self.sim.job_writes, 0)

    def test_usb_loss_marks_job_failed_and_reconnects(self):
        self.start_job(BIG)
        self.run_steps(5)
        job_id = self.service.job.job_id
        self.sim.unplug()
        self.run_steps(2)
        self.assertEqual(self.state, "FALLA")
        failure = self.bus.events("falla")[0]
        self.assertEqual((failure["trabajo_id"], failure["severidad"]), (job_id, "error"))
        self.assertEqual(self.bus.last("panel/cmd")["luz"], "rojo_parpadeo")
        self.assertFalse(self.bus.last("maquina/estado")["conectada"])
        self.assertIsNone(self.journal.open_job())
        self.run_steps(20)
        self.assertEqual(self.state, "FALLA")
        writes = self.sim.job_writes
        self.sim.replug()
        self.run_steps(60, until=lambda: self.state == "LISTO")
        self.run_steps(20)
        self.assertEqual(self.sim.job_writes, writes)        # never resumes by itself
        self.assertEqual(self.sim.state, 0x82)
        self.assertTrue(self.bus.last("maquina/estado")["lista"])

    def test_cancel_while_cutting(self):
        self.start_job(BIG)
        self.run_steps(5)
        self.cmd("trabajo", "cancelar")
        self.run_steps(5)
        self.assertEqual(self.state, "LISTO")
        self.assertEqual([c for c, _ in self.sim.sets if c in (0x270, 0x271, 0x272)],
                         [0x0270, 0x0272, 0x0271])
        self.assertEqual(self.sim.state, 0x82)
        writes = self.sim.job_writes
        self.run_steps(10)
        self.assertEqual(self.sim.job_writes, writes)
        self.assertEqual(len(self.bus.events("cancelado")), 1)
        self.assertIsNone(self.journal.open_job())

    def test_cancel_with_cover_open_releases_the_mill_after_closing(self):
        self.start_job(BIG)
        self.run_steps(5)
        self.sim.open_cover()
        self.run_steps(3)
        self.cmd("trabajo", "cancelar")
        self.run_steps(5)
        self.assertEqual(self.state, "LISTO")
        self.assertTrue(self.sim.state & srm20.STATE_CANCELLED)
        self.assertFalse(self.bus.last("trabajo/estado")["condiciones"]["maquina_lista"])
        self.sim.close_cover()
        self.run_steps(5)
        self.assertEqual(self.sim.state, 0x82)
        self.assertTrue(self.bus.last("trabajo/estado")["condiciones"]["maquina_lista"])

    def test_arming_expires(self):
        self.run_steps(3)
        sha, _ = self.upload()
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        self.assertEqual(self.bus.last("trabajo/estado")["expira_en_s"], 60)
        self.run_steps(310, until=lambda: self.state == "LISTO")
        self.assertEqual(len(self.bus.events("armado_expirado")), 1)
        self.assertEqual(self.sim.job_writes, 0)

    def test_arm_refused_without_panel(self):
        self.heartbeat = False
        self.run_steps(3)
        sha, _ = self.upload()
        self.bus.inject("panel/estado", "en_linea")          # retained status is not a heartbeat
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        self.assertEqual(self.state, "LISTO")
        self.assertEqual(self.bus.events("rechazado")[-1]["detalle"]["motivo"],
                         "panel_fuera_de_linea")

    def test_arm_refused_when_job_exceeds_travel_from_origin(self):
        self.sim.origin = [190000, 50000, -30000, 0, 0, 0]
        self.run_steps(3)
        sha, _ = self.upload()
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        self.assertEqual(self.state, "LISTO")
        refusal = self.bus.events("rechazado")[-1]["detalle"]
        self.assertEqual(refusal["motivo"], "no_cabe_desde_el_origen")
        self.assertIn("X", refusal["explicacion"])

    def test_arm_unknown_file_refused(self):
        self.run_steps(3)
        self.cmd("trabajo", "armar", archivo_sha256="0" * 64)
        self.cmd("trabajo", "armar", archivo_sha256="../../etc/passwd")
        self.run_steps(2)
        self.assertEqual(self.state, "LISTO")
        self.assertEqual(len(self.bus.events("rechazado")), 2)


class StubbornMillTests(ServiceCase):
    """The simulator obeys at once; the real mill may refuse, lag or miss a command."""

    def refuse(self, command, times):
        original = self.sim.vendor_set
        left = [times]

        def vendor_set(value, payload=b""):
            if value == command and left[0] > 0:
                left[0] -= 1
                self.sim.sets.append((value, payload))
                self.sim.busy_polls = 2
                self.sim._refused = True         # flag 0x10 and no effect
                return
            original(value, payload)
        self.sim.vendor_set = vendor_set

    def test_refused_pause_is_retried_until_the_mill_shows_it(self):
        self.start_job(BIG)
        self.refuse(0x0270, 2)
        self.cmd("trabajo", "pausar")
        self.run_steps(3)
        self.assertEqual(self.state, "PAUSADO")
        self.assertFalse(self.sim.state & srm20.STATE_PAUSED)    # still cutting: keep trying
        self.run_steps(15)
        self.assertTrue(self.sim.state & srm20.STATE_PAUSED)
        self.assertEqual(self.sent_to_mill(0x0270), 3)
        self.run_steps(15)
        self.assertEqual(self.sent_to_mill(0x0270), 3)           # and stops once it took effect

    def test_refused_pause_during_cancel_is_retried_and_light_is_not_green(self):
        self.start_job(BIG)
        self.refuse(0x0270, 2)
        self.cmd("trabajo", "cancelar")
        self.run_steps(3)
        self.assertEqual(self.state, "LISTO")
        self.assertTrue(self.bus.last("trabajo/estado")["cancelando"])
        self.assertFalse(self.bus.last("trabajo/estado")["condiciones"]["maquina_lista"])
        self.assertNotEqual(self.bus.last("panel/cmd")["luz"], "verde")
        self.assertFalse(self.bus.last("maquina/estado")["lista"])   # not free until it stopped
        self.cmd("maquina", "jog", eje="x", mm=1)
        self.run_steps(1)
        self.assertIn("cancelando", self.bus.events("rechazado")[-1]["detalle"]["motivo"])
        self.run_steps(20)
        self.assertEqual(self.sim.state, 0x82)
        self.assertIn(0x0272, [c for c, _ in self.sim.sets])
        self.assertFalse(self.bus.last("trabajo/estado")["cancelando"])
        self.assertTrue(self.bus.last("maquina/estado")["lista"])
        self.assertEqual(self.bus.last("panel/cmd")["luz"], "verde")

    def test_cancel_before_the_job_bit_shows_still_cancels(self):
        original = self.sim.vendor_get
        hidden = [0]

        def vendor_get(value, length):                           # job bit lags the first write
            data = original(value, length)
            if value == srm20.VALUE_STATUS and hidden[0] > 0 and self.sim.state & 1:
                hidden[0] -= 1
                return (0x82).to_bytes(4, "little") + data[4:]
            return data
        self.sim.vendor_get = vendor_get
        self.run_steps(3)
        sha, _ = self.upload(BIG)
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        self.press()
        hidden[0] = 12
        self.run_steps(1)
        self.assertGreater(self.sim.job_writes, 0)
        self.cmd("trabajo", "cancelar")
        self.run_steps(2)
        self.assertTrue(self.bus.last("trabajo/estado")["cancelando"])
        self.run_steps(30)
        self.assertIn(0x0272, [c for c, _ in self.sim.sets])
        self.assertEqual(self.sim.state, 0x82)
        self.assertFalse(self.bus.last("trabajo/estado")["cancelando"])

    def test_cover_opened_and_closed_between_polls_is_still_a_pause(self):
        self.start_job(BIG)
        self.run_steps(5)
        self.sim.open_cover()
        self.sim.close_cover()                                   # faster than one poll
        self.run_steps(3)
        self.assertEqual((self.state, self.service.job.reason), ("PAUSADO", "maquina"))
        self.assertEqual(self.sent_to_mill(0x0271), 0)
        self.cmd("trabajo", "reanudar")
        self.run_steps(2)
        self.press()
        self.run_steps(5)
        self.assertEqual(self.state, "CORTANDO")
        self.assertFalse(self.sim.state & srm20.STATE_PAUSED)

    def test_refused_resume_ends_paused_with_the_right_light(self):
        self.start_job(BIG)
        self.cmd("trabajo", "pausar")
        self.run_steps(3)
        self.cmd("trabajo", "reanudar")
        self.run_steps(2)
        self.refuse(0x0271, 1)
        self.press()
        self.run_steps(2)
        self.assertEqual(self.state, "PAUSADO")
        self.assertEqual(self.bus.events("reanudado"), [])
        self.assertEqual(self.bus.last("panel/cmd")["luz"], "ambar")
        self.assertTrue(self.sim.state & srm20.STATE_PAUSED)

    def test_bad_status_after_resume_is_not_a_refused_resume(self):
        self.start_job(BIG)
        self.cmd("trabajo", "pausar")
        self.run_steps(3)
        self.cmd("trabajo", "reanudar")
        self.run_steps(2)
        self.press()
        self.sim.short_ext = 30                                  # short status blocks for a while
        self.run_steps(2)
        self.assertEqual(self.state, "CORTANDO")
        self.assertFalse(self.sim.state & srm20.STATE_PAUSED)

    def test_button_after_expiry_does_not_start(self):
        self.run_steps(3)
        sha, _ = self.upload()
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        armado_id = self.bus.last("panel/cmd")["armado_id"]
        self.clock.now += 70                                     # a long stall, then the press
        self.bus.inject("panel/latido", {"v": 1, "seq": 9})
        self.bus.inject("panel/boton", {"v": 1, "id": "b-late", "armado_id": armado_id})
        self.service.step()
        self.assertEqual(self.state, "LISTO")
        self.assertEqual(self.sim.job_writes, 0)
        self.assertEqual(self.bus.events("iniciado"), [])

    def test_button_with_the_cover_just_opened_does_not_start(self):
        self.run_steps(3)
        sha, _ = self.upload()
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        self.sim.open_cover()
        self.press()
        self.run_steps(2)
        self.assertEqual(self.state, "LISTO")
        self.assertEqual(self.bus.events("iniciado"), [])
        self.assertEqual(self.sim.job_writes, 0)

    def test_spindle_left_on_blocks_arming(self):
        self.sim.state = 0x10182
        self.run_steps(3)
        sha, _ = self.upload()
        self.cmd("trabajo", "armar", archivo_sha256=sha)
        self.run_steps(2)
        self.assertEqual(self.state, "LISTO")

    def test_odd_command_text_does_not_break_the_poll(self):
        self.run_steps(3)
        self.bus.inject("maquina/cmd", {"v": 1, "id": "x1", "accion": "\ud800"})
        self.bus.inject("trabajo/cmd", {"v": 1, "id": "x2", "accion": ["armar"]})
        self.bus.inject("trabajo/cmd", [[[]]])
        self.run_steps(3)
        self.cmd("maquina", "jog", eje="x", mm=1)
        self.run_steps(2)
        self.assertEqual(self.sim.position[0], 51000)


class RecoveryTests(ServiceCase):
    def test_restart_with_open_job_marks_interrupted(self):
        self.start_job(BIG)
        self.run_steps(5)
        job_id = self.service.job.job_id
        self.assertEqual(self.journal.open_job(), job_id)
        self.bus.sent.clear()
        self.service = self.make_service()                   # the service restarts
        self.run_steps(5)
        interrupted = self.bus.events("interrumpido")
        self.assertEqual([e["trabajo_id"] for e in interrupted], [job_id])
        self.assertEqual(self.state, "LISTO")
        self.assertIsNone(self.journal.open_job())
        self.assertTrue(self.sim.state & srm20.STATE_PAUSED)  # paused, not left cutting alone
        self.assertEqual(len(self.bus.events("trabajo_huerfano")), 1)
        self.assertTrue(self.bus.last("trabajo/estado")["maquina_ocupada_sin_trabajo"])
        writes = self.sim.job_writes
        self.cmd("trabajo", "cancelar")                      # the user clears the mill
        self.run_steps(8)
        self.assertEqual(self.sim.state, 0x82)
        self.assertEqual(self.sim.job_writes, writes)
        self.assertEqual(len(self.bus.events("maquina_liberada")), 1)
        self.assertTrue(self.bus.last("trabajo/estado")["condiciones"]["maquina_lista"])

    def test_reenviar_diario_republishes_same_ids(self):
        self.start_job()
        self.run_steps(100, until=lambda: self.state == "LISTO")
        original = [e["id"] for e in self.bus.events()]
        self.assertEqual(len(original), 3)
        self.bus.sent.clear()
        self.cmd("trabajo", "reenviar_diario", trabajos=5)
        self.run_steps(1)
        self.assertEqual([e["id"] for e in self.bus.events()], original)

    def test_starts_without_the_mill(self):
        self.sim.unplug()
        self.run_steps(5)
        self.assertEqual(self.state, "FALLA")
        self.assertFalse(self.bus.last("maquina/estado")["conectada"])
        self.assertEqual(len(self.bus.events("maquina_desconectada")), 1)
        self.sim.replug()
        self.run_steps(60, until=lambda: self.state == "LISTO")


class MachineCommandTests(ServiceCase):
    def test_jog(self):
        self.run_steps(3)
        self.cmd("maquina", "jog", eje="x", mm=1)
        self.run_steps(2)
        self.assertEqual(self.sim.position[0], 51000)
        self.assertEqual(self.bus.last("maquina/estado")["posicion_mm"][0], 51.0)

    def test_jog_refused_while_cutting(self):
        self.start_job(BIG)
        self.cmd("maquina", "jog", eje="x", mm=1)
        self.run_steps(2)
        self.assertNotIn(0x0262, [c for c, _ in self.sim.sets])
        refusal = self.bus.events("rechazado")[-1]
        self.assertEqual(refusal["detalle"]["comando"], "jog")

    def test_jog_refused_outside_limits_and_bad_input(self):
        self.run_steps(3)
        self.cmd("maquina", "jog", eje="z", mm=30)           # Z -20 + 30 > 0
        self.cmd("maquina", "jog", eje="a", mm=1)
        self.cmd("maquina", "jog", eje="x", mm=500)
        self.cmd("maquina", "jog", eje="x", mm="1")
        self.cmd("maquina", "formatear")
        self.bus.inject("maquina/cmd", {"accion": "jog", "eje": "x", "mm": 1})   # no id
        self.bus.inject("maquina/cmd", "jog")
        self.run_steps(2)
        self.assertNotIn(0x0262, [c for c, _ in self.sim.sets])
        self.assertEqual(len(self.bus.events("rechazado")), 6)

    def test_set_origin_and_go_to_it(self):
        self.run_steps(3)
        self.cmd("maquina", "jog", eje="x", mm=5)
        self.run_steps(2)
        self.cmd("maquina", "origen_xy")
        self.run_steps(2)
        self.assertEqual(self.sim.origin[:3], [55000, 50000, -30000])
        self.assertEqual(self.bus.events("origen_fijado")[0]["detalle"]["origen_mm"],
                         [55.0, 50.0, -30.0])
        self.cmd("maquina", "origen_z")
        self.run_steps(2)
        self.assertEqual(self.sim.origin[:3], [55000, 50000, -20000])
        self.assertEqual(self.bus.last("maquina/estado")["origen_mm"], [55.0, 50.0, -20.0])
        self.cmd("maquina", "jog", eje="y", mm=-3)
        self.run_steps(2)
        self.cmd("maquina", "ir_origen", ejes="xy")
        self.run_steps(2)
        self.assertEqual(self.sim.position[:2], [55000, 50000])
        self.cmd("maquina", "view")
        self.run_steps(2)
        self.assertIn((0x3500, b"\xff\xff"), self.sim.sets)

    def test_probe(self):
        surface = -22321
        self.service = self.make_service(probe=lambda: self.sim.position[2] <= surface,
                                         probe_offset_mm=0.08)
        self.run_steps(3)
        self.cmd("maquina", "sondear")
        self.run_steps(2)
        self.assertTrue(self.bus.events("z0_medido"), self.bus.events())
        measured = self.bus.events("z0_medido")[0]["detalle"]
        self.assertTrue(-22.331 <= measured["contacto_mm"] <= -22.321)
        self.assertEqual(self.sim.origin[2], round(measured["contacto_mm"] * 1000) + 80)
        self.assertEqual(self.sim.origin[:2], [50000, 50000])
        self.assertGreater(self.sim.position[2], surface)
        self.assertNotIn(0x3004, [c for c, _ in self.sim.sets])

    def test_probe_without_contact_changes_nothing(self):
        self.service = self.make_service(probe=lambda: False)
        self.run_steps(3)
        self.cmd("maquina", "sondear")
        self.run_steps(2)
        self.assertEqual(len(self.bus.events("z0_fallido")), 1)
        self.assertEqual(self.sim.origin[2], -30000)
        self.assertEqual(self.sim.position[2], -20000)

    def test_probe_not_configured(self):
        self.run_steps(3)
        self.cmd("maquina", "sondear")
        self.run_steps(2)
        self.assertIn("sonda", self.bus.events("rechazado")[0]["detalle"]["motivo"])


class OverrideTests(ServiceCase):
    def test_override_during_a_job(self):
        self.start_job(BIG)
        self.cmd("maquina", "override", avance=50, husillo=60)
        self.run_steps(2)
        self.assertEqual((self.sim.feed_override, self.sim.override), (50, 60))
        machine = self.bus.last("maquina/estado")
        self.assertEqual((machine["override_avance"], machine["override_husillo"]), (50, 60))
        self.assertEqual(self.state, "CORTANDO")
        self.assertEqual(self.bus.events("override")[0]["detalle"], {"avance": 50, "husillo": 60})

    def test_override_only_feed(self):
        self.start_job(BIG)
        self.cmd("maquina", "override", avance=150)
        self.run_steps(2)
        self.assertEqual((self.sim.feed_override, self.sim.override), (150, 100))

    def test_override_out_of_range_or_without_job_is_refused(self):
        self.run_steps(3)
        self.cmd("maquina", "override", avance=50)                # no job
        self.run_steps(2)
        self.assertEqual(self.sim.feed_override, 100)
        self.start_job(BIG)
        for fields in (dict(avance=5), dict(avance=250), dict(husillo=10), dict(husillo=120),
                       dict(avance="50"), dict(avance=True), dict()):
            self.cmd("maquina", "override", **fields)
        self.cmd("maquina", "override", avance=37)                # VPanel only sends steps of 10
        self.run_steps(2)
        self.assertEqual((self.sim.feed_override, self.sim.override), (100, 100))
        self.assertEqual(len(self.bus.events("rechazado")), 9)

    def test_next_job_starts_at_100_again(self):
        self.start_job()
        self.cmd("maquina", "override", avance=200)
        self.run_steps(100, until=lambda: self.state == "LISTO")
        self.assertEqual(self.sim.feed_override, 200)             # persists on the mill
        self.cmd("trabajo", "armar", archivo_sha256=self.service.file["sha256"])
        self.run_steps(2)
        self.assertEqual(self.state, "ARMADO")
        self.assertEqual(self.sim.feed_override, 100)


class VibrationTests(ServiceCase):
    def vibrate(self, peak):
        self.bus.inject("panel/vibracion", {"v": 1, "seq": 1, "rms_g": peak / 3, "pico_g": peak})

    def test_alert_only_while_cutting_and_rate_limited(self):
        self.service = self.make_service(vibration_alert_g=0.5)
        self.vibrate(0.9)                                    # no job: ignored
        self.run_steps(2)
        self.assertEqual(self.bus.events("vibracion_alta"), [])
        self.start_job(BIG)
        self.vibrate(0.2)
        self.run_steps(1)
        self.assertEqual(self.bus.events("vibracion_alta"), [])
        for _ in range(5):                                   # 5 s of strong vibration
            self.vibrate(0.9)
            self.run_steps(5)
        alerts = self.bus.events("vibracion_alta")
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["severidad"], "aviso")
        self.assertEqual(alerts[0]["detalle"]["pico_g"], 0.9)
        self.assertEqual(self.state, "CORTANDO")             # alert only: never pauses

    def test_disabled_by_default_and_bad_payloads_ignored(self):
        self.start_job(BIG)
        self.vibrate(5.0)
        self.bus.inject("panel/vibracion", "ruido")
        self.bus.inject("panel/vibracion", {"pico_g": "alto"})
        self.run_steps(2)
        self.assertEqual(self.bus.events("vibracion_alta"), [])


class LibraryTests(ServiceCase):
    def test_invalid_file_is_rejected_with_reason(self):
        self.run_steps(1)
        sha, reply = self.upload(AIR.replace(b"G0 X0 Y0", b"S7000\r\nG0 X0 Y0", 1), "malo.nc")
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["motivo"], "código no permitido: S7000")
        self.assertEqual((reply["nombre"], reply["sha256"]), ("malo.nc", sha))
        self.assertFalse((self.root / "trabajos" / f"{sha}.nc").exists())

    def test_wrong_hash_and_outside_path_rejected(self):
        self.run_steps(1)
        (self.root / "subidas").mkdir(exist_ok=True)
        path = self.root / "subidas" / "a.nc"
        path.write_bytes(AIR)
        self.cmd("biblioteca", "validar", ruta=str(path), sha256="0" * 64, nombre="a.nc")
        self.run_steps(2)
        self.assertIn("sha256", self.bus.last("biblioteca/evento")["motivo"])
        secret = self.root / "secreto.nc"
        secret.write_bytes(AIR)
        self.cmd("biblioteca", "validar", ruta=str(secret),
                 sha256=hashlib.sha256(AIR).hexdigest(), nombre="x")
        self.run_steps(2)
        self.assertIn("fuera", self.bus.last("biblioteca/evento")["motivo"])
        self.assertTrue(secret.exists())

    def test_stored_file_is_crlf_and_has_metadata(self):
        self.run_steps(1)
        sha, reply = self.upload(AIR.replace(b"\r\n", b"\n"))
        self.assertTrue(reply["ok"])
        self.assertEqual((self.root / "trabajos" / f"{sha}.nc").read_bytes(), AIR_SENT)
        meta = json.loads((self.root / "trabajos" / f"{sha}.json").read_text())
        self.assertEqual(meta["nombre"], "air-test.nc")
        self.assertEqual(meta["max_mm"], [20.0, 20.0, 10.0])

    def test_delete(self):
        self.run_steps(1)
        sha, _ = self.upload()
        self.cmd("biblioteca", "borrar", sha256=sha)
        self.run_steps(1)
        self.assertFalse((self.root / "trabajos" / f"{sha}.nc").exists())
        self.assertEqual(self.bus.last("biblioteca/evento")["accion"], "borrar")


if __name__ == "__main__":
    unittest.main()
