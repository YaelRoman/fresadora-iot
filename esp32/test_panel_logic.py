"""Tests for panel_logic (CPython). Run from the repo root:

    python3 -m unittest esp32/test_panel_logic.py
"""
import json
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import panel_logic as pl  # noqa: E402


class DebouncerTest(unittest.TestCase):
    def test_debounce_single_press(self):
        d = pl.Debouncer(ms=30)
        events = []
        # idle high, then a bouncy press, a long hold, a bouncy release
        trace = [(0, 1), (10, 1), (100, 0), (102, 1), (104, 0), (106, 1), (108, 0)]
        trace += [(t, 0) for t in range(110, 400, 5)]
        trace += [(400, 1), (402, 0), (404, 1)]
        trace += [(t, 1) for t in range(405, 600, 5)]
        for t, level in trace:
            if d.update(level, t):
                events.append(t)
        self.assertEqual(len(events), 1)
        # reported once the level has been stable for 30 ms after the last bounce
        self.assertTrue(138 <= events[0] <= 145, events)

    def test_debounce_ignores_short_glitch(self):
        d = pl.Debouncer(ms=30)
        fired = False
        for t, level in [(0, 1), (50, 0), (60, 0), (70, 1), (80, 1), (200, 1)]:
            fired = d.update(level, t) or fired
        self.assertFalse(fired)

    def test_debounce_two_presses(self):
        d = pl.Debouncer(ms=30)
        count = 0
        for t in range(0, 1000, 5):
            level = 0 if (100 <= t < 300 or 500 <= t < 700) else 1
            if d.update(level, t):
                count += 1
        self.assertEqual(count, 2)

    def test_debounce_held_at_boot_does_not_fire(self):
        # A button already held (or a pin stuck low) when the panel boots is not a press.
        d = pl.Debouncer(ms=30)
        fired = False
        for t in range(0, 500, 5):
            fired = d.update(0, t) or fired
        self.assertFalse(fired)
        # release, then a real press counts
        for t in range(500, 600, 5):
            fired = d.update(1, t) or fired
        self.assertFalse(fired)
        for t in range(600, 700, 5):
            fired = d.update(0, t) or fired
        self.assertTrue(fired)

    def test_two_low_samples_across_a_loop_stall_are_not_a_press(self):
        # Review finding: a noise spike sampled low, then the loop stalls (GC,
        # socket) and the next sample happens to be low too. Time alone passed,
        # but nobody held the button.
        d = pl.Debouncer(ms=30)
        got = [d.update(lv, t) for lv, t in [(1, 0), (0, 10), (1, 11), (0, 12), (0, 45)]]
        self.assertEqual(got, [False] * 5)
        d = pl.Debouncer(ms=30)
        got = [d.update(lv, t) for lv, t in [(1, 0), (1, 1), (0, 2), (0, 3002)]]
        self.assertEqual(got, [False] * 4)
        # four low samples spread over a long time are still not enough
        d = pl.Debouncer()
        got = [d.update(lv, t) for lv, t in [(1, 0), (0, 100), (0, 200), (0, 300), (0, 400)]]
        self.assertEqual(got, [False] * 5)

    def test_needs_minimum_samples_and_minimum_time(self):
        d = pl.Debouncer()
        self.assertGreaterEqual(d.ms, 40)
        self.assertGreaterEqual(d.min_samples, 5)
        # plenty of samples but not enough time (fast loop, 1 ms): no press yet
        d.update(1, 0)
        fired = [t for t in range(1, d.ms + 1) if d.update(0, t)]
        self.assertEqual(fired, [])
        # ... and it fires exactly once, d.ms after the first low sample (t=1)
        fired = [t for t in range(d.ms + 1, 400) if d.update(0, t)]
        self.assertEqual(fired, [d.ms + 1])

    def test_any_change_restarts_the_count(self):
        d = pl.Debouncer(ms=30)
        d.update(1, 0)
        fired = False
        t = 1
        for _ in range(20):                 # 4 low samples, one high, again and again
            for lv in (0, 0, 0, 0, 1):
                fired = d.update(lv, t) or fired
                t += 10
        self.assertFalse(fired)

    def test_held_button_is_one_press_even_with_stalls(self):
        d = pl.Debouncer()
        d.update(1, 0)
        count = 0
        for t in list(range(10, 300, 2)) + [3300, 3302, 9000] + list(range(9002, 9300, 2)):
            count += 1 if d.update(0, t) else 0
        self.assertEqual(count, 1)

    def test_plan_signature_still_works(self):
        d = pl.Debouncer(ms=30)
        out = [d.update(lv, t) for t, lv in [(0, 1)] + [(t, 0) for t in range(100, 200, 5)]]
        self.assertEqual(out.count(True), 1)


class LightTest(unittest.TestCase):
    def test_blink_patterns(self):
        self.assertEqual(pl.light_pattern("verde", 0, True), (1, 0, 0))
        self.assertEqual(pl.light_pattern("verde", 777, True), (1, 0, 0))
        self.assertEqual(pl.light_pattern("ambar", 123, True), (0, 1, 0))
        self.assertEqual(pl.light_pattern("rojo", 456, True), (0, 0, 1))
        # rojo_parpadeo: 2 Hz -> 250 ms on, 250 ms off
        self.assertEqual(pl.light_pattern("rojo_parpadeo", 0, True), (0, 0, 1))
        self.assertEqual(pl.light_pattern("rojo_parpadeo", 249, True), (0, 0, 1))
        self.assertEqual(pl.light_pattern("rojo_parpadeo", 250, True), (0, 0, 0))
        self.assertEqual(pl.light_pattern("rojo_parpadeo", 499, True), (0, 0, 0))
        self.assertEqual(pl.light_pattern("rojo_parpadeo", 500, True), (0, 0, 1))
        self.assertEqual(pl.light_pattern("apagado", 0, True), (0, 0, 0))

    def test_no_broker_blinks_amber(self):
        # 1 Hz -> 500 ms on, 500 ms off, whatever colour was last commanded
        for luz in ("verde", "ambar", "rojo", "rojo_parpadeo", None, "otro"):
            self.assertEqual(pl.light_pattern(luz, 0, False), (0, 1, 0))
            self.assertEqual(pl.light_pattern(luz, 499, False), (0, 1, 0))
            self.assertEqual(pl.light_pattern(luz, 500, False), (0, 0, 0))
            self.assertEqual(pl.light_pattern(luz, 999, False), (0, 0, 0))
            self.assertEqual(pl.light_pattern(luz, 1000, False), (0, 1, 0))

    def test_unknown_state_with_broker_is_not_a_colour(self):
        # Connected but no command received yet: short green wink every 2 s,
        # never a steady colour that could be read as a machine state.
        on = [t for t in range(0, 4000, 10) if pl.light_pattern(None, t, True) != (0, 0, 0)]
        self.assertTrue(on)
        self.assertTrue(len(on) * 10 <= 2 * pl.WINK_ON_MS)
        for t in on:
            self.assertEqual(pl.light_pattern(None, t, True), (1, 0, 0))
        self.assertEqual(pl.light_pattern("no_existe", 0, True), pl.light_pattern(None, 0, True))


class VibrationTest(unittest.TestCase):
    def test_vibration_at_rest_is_near_zero(self):
        w = pl.VibrationWindow()
        for _ in range(200):
            w.add(0.0, 0.0, 1.0)
        rms, peak = w.result()
        self.assertAlmostEqual(rms, 0.0, places=6)
        self.assertAlmostEqual(peak, 0.0, places=6)
        # tilted sensor at rest: still |a| = 1 g
        for _ in range(200):
            w.add(0.6, 0.0, 0.8)
        rms, peak = w.result()
        self.assertAlmostEqual(rms, 0.0, places=6)
        self.assertAlmostEqual(peak, 0.0, places=6)

    def test_vibration_peak(self):
        w = pl.VibrationWindow()
        for _ in range(99):
            w.add(0.0, 0.0, 1.0)
        w.add(0.0, 0.0, 3.0)  # one 2 g spike over gravity
        rms, peak = w.result()
        self.assertAlmostEqual(peak, 2.0, places=6)
        self.assertAlmostEqual(rms, math.sqrt(4.0 / 100), places=6)

    def test_vibration_peak_counts_dips_below_1g(self):
        w = pl.VibrationWindow()
        w.add(0.0, 0.0, 1.0)
        w.add(0.0, 0.0, 0.25)
        rms, peak = w.result()
        self.assertAlmostEqual(peak, 0.75, places=6)

    def test_vibration_result_resets_and_empty_is_zero(self):
        w = pl.VibrationWindow()
        self.assertEqual(w.result(), (0.0, 0.0))
        w.add(0.0, 0.0, 2.0)
        self.assertEqual(w.count, 1)
        w.result()
        self.assertEqual(w.count, 0)
        self.assertEqual(w.result(), (0.0, 0.0))


class BuzzerTest(unittest.TestCase):
    def test_buzz_table(self):
        self.assertEqual(pl.BUZZ, {
            "armado": [(2000, 100)],
            "fin": [(1500, 150), (2000, 150)],
            "pausa": [(800, 400)],
        })

    def test_buzzer_player_sequences_notes(self):
        b = pl.BuzzerPlayer()
        self.assertEqual(b.freq(0), 0)
        self.assertTrue(b.start("fin", 1000))
        self.assertEqual(b.freq(1000), 1500)
        self.assertEqual(b.freq(1149), 1500)
        self.assertEqual(b.freq(1150), 2000)
        self.assertEqual(b.freq(1299), 2000)
        self.assertEqual(b.freq(1300), 0)
        self.assertEqual(b.freq(5000), 0)

    def test_buzzer_player_unknown_name_is_silent(self):
        b = pl.BuzzerPlayer()
        self.assertFalse(b.start("sirena", 0))
        self.assertFalse(b.start(None, 0))
        self.assertEqual(b.freq(10), 0)


class CommandTest(unittest.TestCase):
    def test_parse_cmd_ok(self):
        raw = b'{"v":1,"id":"t1","luz":"ambar","buzzer":"armado","armado_id":"a1"}'
        self.assertEqual(pl.parse_cmd(raw), {
            "id": "t1", "luz": "ambar", "buzzer": "armado", "armado_id": "a1"})

    def test_parse_cmd_optional_fields(self):
        self.assertEqual(pl.parse_cmd('{"v":1,"id":"x","luz":"verde"}'), {
            "id": "x", "luz": "verde", "buzzer": None, "armado_id": None})
        self.assertEqual(pl.parse_cmd('{"v":1,"luz":"rojo","buzzer":null,"armado_id":null}'), {
            "id": None, "luz": "rojo", "buzzer": None, "armado_id": None})

    def test_parse_cmd_rejects_garbage(self):
        for raw in (b"", b"hola", b"[1,2]", b'"x"', b"{", b'{"luz":"verde"}',
                    b'{"v":2,"luz":"verde"}', b"\xff\xfe"):
            self.assertIsNone(pl.parse_cmd(raw), raw)

    def test_parse_cmd_bad_field_types_are_dropped(self):
        got = pl.parse_cmd('{"v":1,"id":7,"luz":"morado","buzzer":"sirena","armado_id":{"a":1}}')
        self.assertEqual(got, {"id": None, "luz": None, "buzzer": None, "armado_id": None})

    def test_recent_ids_drop_duplicates(self):
        r = pl.RecentIds(size=3)
        self.assertFalse(r.seen("a"))
        self.assertTrue(r.seen("a"))
        self.assertFalse(r.seen("b"))
        self.assertFalse(r.seen("c"))
        self.assertFalse(r.seen("d"))  # "a" falls out of the window
        self.assertFalse(r.seen("a"))
        self.assertFalse(r.seen(None))
        self.assertFalse(r.seen(None))  # commands without id are never duplicates


class OutboxTest(unittest.TestCase):
    def test_press_builds_contract_payload(self):
        o = pl.ButtonOutbox("ab12cd34")
        o.press("a1", 1000)
        p = o.due("a1", 1000)
        self.assertEqual(p, {"v": 1, "id": "b-ab12cd34-1", "armado_id": "a1"})
        json.dumps(p)

    def test_ids_are_unique_per_press_and_per_boot(self):
        o = pl.ButtonOutbox("aaaa")
        o.press("a1", 0)
        first = o.due("a1", 0)["id"]
        o.acked()
        o.press("a1", 100)
        second = o.due("a1", 100)["id"]
        self.assertNotEqual(first, second)
        other_boot = pl.ButtonOutbox("bbbb")
        other_boot.press("a1", 0)
        self.assertNotEqual(first, other_boot.due("a1", 0)["id"])

    def test_retries_same_id_until_acked(self):
        o = pl.ButtonOutbox("n", retry_ms=1000, max_age_ms=5000)
        o.press("a1", 0)
        p = o.due("a1", 0)
        o.sent(0)
        self.assertIsNone(o.due("a1", 500))        # waiting for PUBACK
        again = o.due("a1", 1000)                   # retry, same id
        self.assertEqual(again["id"], p["id"])
        self.assertTrue(o.retransmit)
        o.sent(1000)
        o.acked()
        self.assertIsNone(o.due("a1", 3000))
        self.assertFalse(o.pending)

    def test_connection_lost_drops_the_pending_press(self):
        # A press must never go out on a later connection: the armado_id it
        # carries was learned before the disconnect.
        o = pl.ButtonOutbox("n", retry_ms=1000, max_age_ms=5000)
        o.press("a1", 0)
        o.due("a1", 0)
        o.sent(0)
        o.connection_lost()
        self.assertFalse(o.pending)
        self.assertEqual(o.dropped, 1)
        self.assertIsNone(o.due("a1", 200))
        self.assertIsNone(o.due("a1", 2500))
        o.connection_lost()                 # nothing pending: nothing to count
        self.assertEqual(o.dropped, 1)
        o.press("a1", 3000)                 # the next press starts clean
        p = o.due("a1", 3000)
        self.assertEqual(p["id"], "b-n-2")
        self.assertFalse(o.retransmit)

    def test_press_dropped_when_armado_changed(self):
        o = pl.ButtonOutbox("n")
        o.press("a1", 0)
        self.assertIsNone(o.due("a2", 100))
        self.assertFalse(o.pending)
        self.assertIsNone(o.due("a1", 200))  # stays dropped
        o.press("a1", 300)
        self.assertIsNone(o.due(None, 400))
        self.assertFalse(o.pending)

    def test_press_dropped_when_too_old(self):
        o = pl.ButtonOutbox("n", retry_ms=1000, max_age_ms=5000)
        o.press("a1", 0)
        self.assertIsNone(o.due("a1", 5001))
        self.assertFalse(o.pending)

    def test_new_press_replaces_pending_one(self):
        o = pl.ButtonOutbox("n")
        o.press("a1", 0)
        o.press("a1", 50)
        self.assertEqual(o.due("a1", 60)["id"], "b-n-2")


class BackoffTest(unittest.TestCase):
    def test_backoff_grows_and_caps_and_resets(self):
        b = pl.Backoff(first_ms=1000, max_ms=8000)
        self.assertEqual([b.next() for _ in range(6)], [1000, 2000, 4000, 8000, 8000, 8000])
        b.reset()
        self.assertEqual(b.next(), 1000)


class PayloadTest(unittest.TestCase):
    def test_latido_payload(self):
        self.assertEqual(pl.latido_payload(7, 12345, True),
                         {"v": 1, "seq": 7, "uptime_ms": 12345, "mpu": True})

    def test_vibracion_payload_rounds(self):
        p = pl.vibracion_payload(3, 0.0123456, 1.98765432)
        self.assertEqual(p, {"v": 1, "seq": 3, "rms_g": 0.0123, "pico_g": 1.9877})

    def test_topics(self):
        self.assertEqual(pl.ROOT, "ibero/iot/alumno08/fresadora")
        self.assertEqual(pl.T_ESTADO, pl.ROOT + "/panel/estado")
        self.assertEqual(pl.T_LATIDO, pl.ROOT + "/panel/latido")
        self.assertEqual(pl.T_BOTON, pl.ROOT + "/panel/boton")
        self.assertEqual(pl.T_VIBRACION, pl.ROOT + "/panel/vibracion")
        self.assertEqual(pl.T_CMD, pl.ROOT + "/panel/cmd")

    def test_mpu_raw_to_g(self):
        # +-8 g range: 4096 LSB/g, big-endian signed
        raw = bytes([0x10, 0x00, 0xF0, 0x00, 0x00, 0x00])
        self.assertEqual(pl.accel_g(raw), (1.0, -1.0, 0.0))

    def test_all_zero_or_all_ff_raw_sample_is_not_plausible(self):
        self.assertFalse(pl.accel_raw_plausible(bytes(6)))
        self.assertFalse(pl.accel_raw_plausible(bytearray(b"\xff" * 6)))
        self.assertTrue(pl.accel_raw_plausible(bytes([0, 0, 0, 0, 0x10, 0])))
        self.assertTrue(pl.accel_raw_plausible(bytes([0xFF, 0xFF, 0xFF, 0xF0, 0xFF, 0xFF])))
        self.assertTrue(pl.accel_raw_plausible(bytes([0, 0, 0, 0, 0, 0xFF])))

    def test_buzzer_total_length(self):
        b = pl.BuzzerPlayer()
        self.assertEqual(b.total_ms(), 0)
        b.start("fin", 0)
        self.assertEqual(b.total_ms(), 300)
        b.stop()
        self.assertEqual(b.total_ms(), 0)


if __name__ == "__main__":
    unittest.main()
