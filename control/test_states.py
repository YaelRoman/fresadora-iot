import unittest

from fresadora import states
from fresadora.states import ARMADO, CORTANDO, FALLA, LISTO, PAUSADO, Conditions, Job

IDLE, RUNNING, ENDING = 0x82, 0x983, 0x83


def cond(now=0.0, **changes):
    values = dict(machine_idle=True, cover_closed=True, panel_seen_at=now,
                  overrides_ok=True, file_fits=True)
    values.update(changes)
    return Conditions(**values)


def kinds(actions):
    return [a[0] for a in actions]


def events(actions):
    return [a[1] for a in actions if a[0] == "event"]


def event(actions, tipo):
    return next(a for a in actions if a[0] == "event" and a[1] == tipo)


def cutting_job(now=0.0):
    job = Job()
    job.arm(7, cond(now), now)
    job.button(job.armado_id, "b-1", now)
    assert job.state == CORTANDO
    return job


class ArmTests(unittest.TestCase):
    def test_arm_requires_all_conditions(self):
        cases = {
            "maquina_no_lista": dict(machine_idle=False),
            "tapa_abierta": dict(cover_closed=False),
            "panel_fuera_de_linea": dict(panel_seen_at=-10.0),
            "overrides_no_100": dict(overrides_ok=False),
            "no_cabe_desde_el_origen": dict(file_fits=False),
        }
        for name, change in cases.items():
            job = Job()
            actions = job.arm(1, cond(**change), 0.0)
            self.assertEqual(job.state, LISTO, name)
            self.assertEqual(event(actions, "rechazado")[3]["motivo"], name)
            self.assertIsNone(job.job_id)

    def test_arm_ok(self):
        job = Job()
        actions = job.arm(1, cond(), 0.0)
        self.assertEqual(job.state, ARMADO)
        self.assertEqual(("panel", "ambar", "armado", job.armado_id), actions[1])
        self.assertEqual(event(actions, "armado")[4], 1)

    def test_retained_online_without_heartbeat_is_offline(self):
        job = Job()
        actions = job.arm(1, cond(panel_seen_at=None), 0.0)
        self.assertEqual(job.state, LISTO)
        self.assertEqual(event(actions, "rechazado")[3]["motivo"], "panel_fuera_de_linea")

    def test_arm_refused_when_job_exceeds_travel_from_origin(self):
        job = Job()
        job.arm(1, cond(file_fits=False), 0.0)
        self.assertEqual(job.state, LISTO)

    def test_second_arm_is_refused(self):
        job = Job()
        job.arm(1, cond(), 0.0)
        first = job.armado_id
        actions = job.arm(2, cond(), 1.0)
        self.assertEqual(events(actions), ["rechazado"])
        self.assertEqual((job.job_id, job.armado_id), (1, first))

    def test_arming_expires_after_60s(self):
        job = Job()
        job.arm(1, cond(), 0.0)
        self.assertEqual(job.tick(cond(59.0), IDLE, False, 59.0), [])
        actions = job.tick(cond(60.0), IDLE, False, 60.0)
        self.assertEqual(job.state, LISTO)
        self.assertEqual(events(actions), ["armado_expirado"])
        self.assertIn(("panel", "verde", None, None), actions)
        self.assertIsNone(job.job_id)

    def test_condition_lost_while_armed_disarms(self):
        job = Job()
        job.arm(1, cond(), 0.0)
        actions = job.tick(cond(1.0, cover_closed=False), 0x20082, False, 1.0)
        self.assertEqual(job.state, LISTO)
        self.assertEqual(event(actions, "desarmado")[3]["motivo"], "tapa_abierta")

    def test_cancel_while_armed_disarms_without_machine_command(self):
        job = Job()
        job.arm(1, cond(), 0.0)
        actions = job.cancel()
        self.assertEqual(job.state, LISTO)
        self.assertNotIn("machine_cancel", kinds(actions))


class ButtonTests(unittest.TestCase):
    def test_button_with_current_armado_starts(self):
        job = Job()
        job.arm(1, cond(), 0.0)
        actions = job.button(job.armado_id, "b-1", 1.0)
        self.assertEqual(job.state, CORTANDO)
        self.assertEqual(actions[0], ("start_sending",))
        self.assertIn(("panel", "rojo", None, None), actions)
        self.assertEqual(events(actions), ["iniciado"])

    def test_button_with_stale_armado_ignored(self):
        job = Job()
        job.arm(1, cond(), 0.0)
        old = job.armado_id
        job.tick(cond(61.0), IDLE, False, 61.0)
        job.arm(2, cond(62.0), 62.0)
        actions = job.button(old, "b-1", 63.0)
        self.assertEqual(job.state, ARMADO)
        self.assertEqual(events(actions), ["boton_ignorado"])
        self.assertNotIn("start_sending", kinds(actions))

    def test_button_without_armado_ignored(self):
        job = Job()
        self.assertNotIn("start_sending", kinds(job.button(None, "b-1", 0.0)))
        job.arm(1, cond(), 0.0)
        self.assertNotIn("start_sending", kinds(job.button(None, "b-2", 0.0)))
        self.assertNotIn("start_sending", kinds(job.button("", "b-3", 0.0)))
        self.assertEqual(job.state, ARMADO)

    def test_duplicate_button_starts_once(self):
        job = Job()
        job.arm(1, cond(), 0.0)
        armado = job.armado_id
        first = job.button(armado, "b-1", 1.0)
        second = job.button(armado, "b-1", 1.1)
        self.assertEqual(kinds(first).count("start_sending"), 1)
        self.assertEqual(second, [])


class CuttingTests(unittest.TestCase):
    def test_cover_open_pauses_without_command(self):
        job = cutting_job()
        actions = job.tick(cond(1.0, cover_closed=False), 0x200a3, False, 1.0)
        self.assertEqual((job.state, job.reason), (PAUSADO, "tapa"))
        self.assertNotIn("machine_pause", kinds(actions))
        self.assertIn(("panel", "ambar", "pausa", None), actions)

    def test_panel_lost_pauses_machine(self):
        job = cutting_job()
        self.assertEqual(job.tick(cond(0.0), RUNNING, False, 2.9), [])
        actions = job.tick(cond(0.0), RUNNING, False, 3.0)
        self.assertEqual((job.state, job.reason), (PAUSADO, "panel"))
        self.assertEqual(actions[0], ("machine_pause",))

    def test_user_pause(self):
        job = cutting_job()
        actions = job.pause()
        self.assertEqual((job.state, job.reason), (PAUSADO, "usuario"))
        self.assertEqual(actions[0], ("machine_pause",))
        self.assertEqual(events(job.pause()), ["rechazado"])

    def test_resume_needs_closed_cover_and_button(self):
        job = cutting_job()
        job.tick(cond(1.0, cover_closed=False), 0x200a3, False, 1.0)
        refused = job.resume(cond(2.0, cover_closed=False), 2.0)
        self.assertEqual(job.state, PAUSADO)
        self.assertEqual(event(refused, "rechazado")[3]["motivo"], "tapa_abierta")
        refused = job.resume(cond(2.0, panel_seen_at=None), 2.0)
        self.assertEqual(event(refused, "rechazado")[3]["motivo"], "panel_fuera_de_linea")
        actions = job.resume(cond(3.0), 3.0)
        self.assertEqual(job.state, ARMADO)
        self.assertTrue(job.resuming)
        self.assertNotIn("machine_resume", kinds(actions))
        actions = job.button(job.armado_id, "b-2", 4.0)
        self.assertEqual(job.state, CORTANDO)
        self.assertEqual(actions[0], ("machine_resume",))
        self.assertNotIn("start_sending", kinds(actions))

    def test_resume_arming_expires_back_to_pause(self):
        job = cutting_job()
        job.pause()
        job.resume(cond(1.0), 1.0)
        actions = job.tick(cond(61.0), 0xa3, False, 61.0)
        self.assertEqual((job.state, job.reason), (PAUSADO, "usuario"))
        self.assertEqual(events(actions), ["rearmado_cancelado"])
        self.assertEqual(job.job_id, 7)

    def test_cover_opened_while_waiting_for_resume_button(self):
        job = cutting_job()
        job.pause()
        job.resume(cond(1.0), 1.0)
        job.tick(cond(2.0, cover_closed=False), 0x200a3, False, 2.0)
        self.assertEqual((job.state, job.reason), (PAUSADO, "tapa"))

    def test_resume_refused_by_machine_goes_back_to_pause(self):
        job = cutting_job()
        job.pause()
        job.resume(cond(1.0), 1.0)
        job.button(job.armado_id, "b-2", 2.0)
        job.resume_refused("tapa")
        self.assertEqual((job.state, job.reason), (PAUSADO, "tapa"))

    def test_mill_returning_after_resume_is_not_a_machine_pause(self):
        # Real SRM-20, 2026-12-01: after 0x0271 the mill keeps the paused bit for many
        # seconds while it lowers Z and spins up (0xda3, 0x10d23): it is resuming, not paused.
        job = cutting_job()
        job.pause()
        job.resume(cond(1.0), 1.0)
        job.button(job.armado_id, "b-2", 2.0)
        for now, word in ((3.0, 0xa3), (5.0, 0xda3), (9.0, 0x10d23), (14.0, 0x10da3)):
            self.assertEqual(job.tick(cond(now), word, False, now), [], hex(word))
            self.assertEqual(job.state, CORTANDO)
        self.assertEqual(job.tick(cond(20.0), RUNNING, False, 20.0), [])

    def test_mill_still_paused_and_not_moving_after_resume_is_a_machine_pause(self):
        job = cutting_job()
        job.pause()
        job.resume(cond(1.0), 1.0)
        job.button(job.armado_id, "b-2", 2.0)
        job.tick(cond(3.0), 0xa3, False, 3.0)
        job.tick(cond(5.0), 0xa3, False, 5.0)
        self.assertEqual((job.state, job.reason), (PAUSADO, "maquina"))

    def test_job_ends_after_bytes_and_idle(self):
        job = cutting_job()
        self.assertEqual(job.tick(cond(1.0), RUNNING, False, 1.0), [])
        self.assertEqual(job.tick(cond(2.0), RUNNING, True, 2.0), [])
        self.assertEqual(job.tick(cond(3.0), ENDING, True, 3.0), [])
        actions = job.tick(cond(4.0), IDLE, True, 4.0)
        self.assertEqual(job.state, LISTO)
        self.assertEqual(event(actions, "terminado")[4], 7)
        self.assertIn(("panel", "verde", "fin", None), actions)
        self.assertIsNone(job.job_id)

    def test_job_does_not_end_while_bytes_remain(self):
        job = cutting_job()
        job.tick(cond(1.0), RUNNING, False, 1.0)
        self.assertEqual(job.tick(cond(2.0), IDLE, False, 2.0), [])
        self.assertEqual(job.state, CORTANDO)

    def test_idle_before_job_bit_is_not_the_end(self):
        job = cutting_job()
        self.assertEqual(job.tick(cond(1.0), IDLE, True, 1.0), [])   # status lags the write
        self.assertEqual(job.state, CORTANDO)
        job.tick(cond(1.2), RUNNING, True, 1.2)
        job.tick(cond(1.4), IDLE, True, 1.4)
        self.assertEqual(job.state, LISTO)

    def test_tiny_job_ends_even_if_job_bit_was_never_seen(self):
        job = cutting_job()
        job.tick(cond(1.0), IDLE, True, 1.0)
        actions = job.tick(cond(6.5), IDLE, True, 6.5)
        self.assertEqual(events(actions), ["terminado"])

    def test_cancel_from_pause(self):
        job = cutting_job()
        job.pause()
        actions = job.cancel()
        self.assertEqual(job.state, LISTO)
        self.assertEqual(actions[0], ("machine_cancel",))
        self.assertEqual(event(actions, "cancelado")[4], 7)

    def test_cancel_while_cutting(self):
        job = cutting_job()
        self.assertEqual(job.cancel()[0], ("machine_cancel",))
        self.assertEqual(job.state, LISTO)

    def test_cancel_with_nothing_is_refused(self):
        self.assertEqual(events(Job().cancel()), ["rechazado"])


class DeviceTests(unittest.TestCase):
    def test_usb_lost_fails_job_and_back_returns_listo(self):
        job = cutting_job()
        actions = job.usb_lost()
        self.assertEqual(job.state, FALLA)
        self.assertEqual(event(actions, "falla")[4], 7)
        self.assertIn(("panel", "rojo_parpadeo", None, None), actions)
        self.assertEqual(job.usb_lost(), [])
        self.assertEqual(events(job.arm(8, cond(), 1.0)), ["rechazado"])
        actions = job.usb_back()
        self.assertEqual(job.state, LISTO)
        self.assertIsNone(job.job_id)
        self.assertNotIn("start_sending", kinds(actions))
        self.assertNotIn("machine_resume", kinds(actions))

    def test_usb_lost_while_idle(self):
        job = Job()
        self.assertEqual(events(job.usb_lost()), ["maquina_desconectada"])
        self.assertEqual(job.state, FALLA)

    def test_interrupted_on_start(self):
        job = Job()
        actions = job.interrupted_on_start(12)
        self.assertEqual(job.state, LISTO)
        self.assertEqual(event(actions, "interrumpido")[4], 12)

    def test_machine_idle_helper(self):
        self.assertTrue(states.machine_idle(0x82))
        self.assertTrue(states.machine_idle(0x20082))
        for word in (0x980, 0x983, 0x83, 0x200a3, 0xa2):
            self.assertFalse(states.machine_idle(word), hex(word))


if __name__ == "__main__":
    unittest.main()
