import json
import tempfile
import unittest
import uuid
from pathlib import Path

import srm20
from fresadora import contract
from fresadora.journal import Journal
from fresadora.states import Job
from sim import sim_machine


class ContractTests(unittest.TestCase):
    def test_topics(self):
        self.assertEqual(contract.topic("trabajo/cmd"), "ibero/iot/alumno08/fresadora/trabajo/cmd")

    def test_duplicate_filter(self):
        seen = contract.DuplicateFilter()
        self.assertFalse(seen.seen("a"))
        self.assertTrue(seen.seen("a"))
        self.assertFalse(seen.seen("b"))

    def test_duplicate_filter_is_bounded(self):
        seen = contract.DuplicateFilter(size=4)
        for index in range(10):
            seen.seen(str(index))
        self.assertEqual(len(seen._ids), 4)
        self.assertTrue(seen.seen("9"))
        self.assertFalse(seen.seen("0"))     # forgotten: fell out of the window

    def test_machine_payload_cover_flag(self):
        self.assertEqual(contract.machine_state_payload(srm20.Status(0x82, 0))["tapa"], "cerrada")
        payload = contract.machine_state_payload(srm20.Status(0x200a3, 0))
        self.assertEqual(payload["tapa"], "abierta")
        self.assertFalse(payload["lista"])

    def test_machine_payload_fields(self):
        sim, machine = sim_machine(position=(21340, 26130, -49820, 0, 0, 0))
        sim.feed_override = 150
        ext = machine.full_extended_status()
        payload = contract.machine_state_payload(machine.status(), ext,
                                                 origin=(20000, 20000, -50000, 0, 0, 0))
        self.assertEqual(payload["posicion_mm"], [21.34, 26.13, -49.82])
        self.assertEqual(payload["posicion_trabajo_mm"], [1.34, 6.13, 0.18])
        self.assertEqual((payload["override_avance"], payload["override_husillo"]), (150, 100))
        self.assertEqual(payload["v"], 1)
        json.dumps(payload)

    def test_machine_payload_disconnected(self):
        payload = contract.machine_state_payload(None)
        self.assertFalse(payload["conectada"])

    def test_event_has_uuid(self):
        first = contract.event_payload("iniciado", "info", {"a": 1}, 3)
        second = contract.event_payload("iniciado", "info", {"a": 1}, 3)
        uuid.UUID(first["id"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual((first["trabajo_id"], first["v"]), (3, 1))
        self.assertTrue(first["creado"].endswith("Z"))

    def test_job_payload(self):
        payload = contract.job_state_payload(Job(), {"panel_en_linea": False})
        self.assertEqual(payload["estado"], "LISTO")
        self.assertFalse(payload["panel_en_linea"])


class JournalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.journal = Journal(Path(folder.name) / "diario")

    def add(self, job_id, tipo):
        self.journal.append(job_id, contract.event_payload(tipo, "info", {}, job_id))

    def test_journal_finds_open_job(self):
        self.add(1, "armado"); self.add(1, "iniciado"); self.add(1, "terminado")
        self.add(2, "armado"); self.add(2, "iniciado"); self.add(2, "pausado")
        self.assertEqual(self.journal.open_job(), 2)
        self.assertEqual([e["tipo"] for e in self.journal.events(2)],
                         ["armado", "iniciado", "pausado"])

    def test_journal_closed_job_not_open(self):
        self.add(1, "armado"); self.add(1, "iniciado"); self.add(1, "cancelado")
        self.assertIsNone(self.journal.open_job())

    def test_armed_but_never_started_is_not_open(self):
        self.add(1, "armado"); self.add(1, "iniciado"); self.add(1, "terminado")
        self.add(2, "armado"); self.add(2, "armado_expirado")
        self.assertIsNone(self.journal.open_job())

    def test_next_id_and_machine_events(self):
        self.assertEqual(self.journal.next_id(), 1)
        self.journal.append(None, contract.event_payload("rechazado", "aviso", {}, None))
        self.assertEqual(self.journal.job_ids(), [])
        self.add(4, "armado")
        self.assertEqual(self.journal.next_id(), 5)
        self.assertEqual(self.journal.job_ids(), [4])

    def test_ids_are_never_reused(self):
        first = self.journal.next_id()
        self.assertEqual(self.journal.next_id(), first + 1)      # reserved even if never written
        self.add(first + 1, "armado")
        for path in self.journal.dir.glob("*.jsonl"):
            path.unlink()                                        # someone cleans the folder
        self.assertEqual(Journal(self.journal.dir).next_id(), first + 2)

    def test_machine_file_is_rotated(self):
        import fresadora.journal as module
        old, module.MAX_MACHINE_BYTES = module.MAX_MACHINE_BYTES, 500
        self.addCleanup(setattr, module, "MAX_MACHINE_BYTES", old)
        for _ in range(20):
            self.journal.append(None, contract.event_payload("rechazado", "aviso", {}, None))
        self.assertLess((self.journal.dir / "0.jsonl").stat().st_size, 1200)
        self.assertTrue((self.journal.dir / "0.jsonl.1").exists())

    def test_truncated_line_is_skipped(self):
        self.add(1, "iniciado")
        with (self.journal.dir / "1.jsonl").open("a") as handle:
            handle.write('{"tipo": "termi')
        self.assertEqual(len(self.journal.events(1)), 1)
        self.assertEqual(self.journal.open_job(), 1)


if __name__ == "__main__":
    unittest.main()
