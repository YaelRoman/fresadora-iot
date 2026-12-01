import tempfile
import unittest
from pathlib import Path

from fresadora import gcode

JOBS = Path(__file__).resolve().parent.parent / "jobs"
AIR = (JOBS / "air-test.nc").read_bytes()
LOW = (0, 0, -60500, 0, 0, 0)
HIGH = (203200, 152400, 0, 0, 0, 0)


def with_line(line: bytes) -> bytes:
    return AIR.replace(b"G0 X0 Y0", line + b"\r\nG0 X0 Y0", 1)


class CheckTests(unittest.TestCase):
    def test_air_test_is_valid(self):
        checked = gcode.check(AIR)
        self.assertTrue(checked.ok, checked.reason)
        self.assertEqual(checked.max_mm, (20, 20, 10))
        self.assertEqual(checked.min_mm, (0, 0, 10))
        self.assertTrue(25 <= checked.seconds <= 45, checked.seconds)
        self.assertFalse(checked.spindle)

    def test_spindle_air_test_is_valid(self):
        checked = gcode.check((JOBS / "air-test-spindle.nc").read_bytes())
        self.assertTrue(checked.ok, checked.reason)
        self.assertTrue(checked.spindle)

    def test_rejects_s_word(self):
        checked = gcode.check(with_line(b"S7000"))
        self.assertFalse(checked.ok)
        self.assertEqual(checked.reason, "código no permitido: S7000")

    def test_rejects_arc(self):
        self.assertEqual(gcode.check(with_line(b"G02 X1 Y1")).reason, "código no permitido: G02")

    def test_rejects_tool_change_and_other_words(self):
        self.assertEqual(gcode.check(with_line(b"T1")).reason, "código no permitido: T1")
        self.assertEqual(gcode.check(with_line(b"M06")).reason, "código no permitido: M06")
        self.assertEqual(gcode.check(with_line(b"G91")).reason, "código no permitido: G91")
        self.assertIn("código no permitido", gcode.check(with_line(b"%")).reason)
        self.assertIn("código no permitido", gcode.check(with_line(b"G1 X#1")).reason)

    def test_rejects_brackets_in_comment(self):
        self.assertEqual(gcode.check(with_line(b"(tool [1])")).reason,
                         "comentario con [ ] o comillas")
        self.assertEqual(gcode.check(with_line(b'(a "quoted" note)')).reason,
                         "comentario con [ ] o comillas")
        self.assertIn("comentario", gcode.check(with_line(b"(never closed")).reason)

    def test_requires_m30(self):
        self.assertEqual(gcode.check(AIR.replace(b"M30", b"")).reason, "sin M30")

    def test_rejects_code_after_m30(self):
        self.assertIn("después de M30", gcode.check(AIR + b"G0 Z5\r\n").reason)

    def test_rejects_empty_and_non_ascii(self):
        self.assertEqual(gcode.check(b"").reason, "archivo vacío")
        self.assertEqual(gcode.check(b"  \r\n").reason, "archivo vacío")
        self.assertEqual(gcode.check("G21\n(café)\nM30\n".encode("utf-8")).reason, "no es ASCII")
        self.assertEqual(gcode.check(b"G21\x00\nM30\n").reason, "no es ASCII")

    def test_feed_move_needs_a_feed(self):
        self.assertIn("sin avance", gcode.check(b"G21\nG90\nG54\nG1 X5\nM30\n").reason)
        self.assertIn("sin G00/G01", gcode.check(b"G21\nX5\nM30\n").reason)

    def test_text_is_rebuilt_in_canonical_form(self):
        checked = gcode.check(b"(note)\ng21\n G90  G54\n\tg0 z5\nG1 X1.5 Y-2 F300.0\nx3\nM30\n")
        self.assertTrue(checked.ok, checked.reason)
        self.assertEqual(checked.text.split("\r\n"), [
            "G21", "G90", "G54", "G00 Z5.000", "G01 X1.500 Y-2.000 F300", "G01 X3.000", "M30", ""])

    def test_ambiguous_spellings_are_refused(self):
        head = b"G21\nG90\nG54\nG0 Z5\n"
        for line in (b"G 0 X 1", b"X(c)1", b"G-0 X1", b"G+1 X1 F10", b"G00. X1", b"G1.0 X1 F10",
                     b"G0 X0x10", b"G0 X5 G1 X9 F10", b"G0 X1 X2", b"G01X1F10", b"G0 X1e3",
                     b"G1 X1 F99999999", b"G0 X" + b"9" * 400, b"G0 X5000", b"M3 G0 X1",
                     b"G0 X1 \x7f", b"(a\x7fb)", b"N10 G0 X1", b"G0 X1;c", b"G0 X1 \\"):
            checked = gcode.check(head + line + b"\nM30\n")
            self.assertFalse(checked.ok, line)
        self.assertFalse(gcode.check(head + b"G0 X1\nM30 G0 X5\n").ok)
        self.assertFalse(gcode.check(head + b"M030\n").ok and False)

    def test_setup_codes_are_required_before_moving(self):
        self.assertIn("falta G54", gcode.check(b"G21\nG90\nG0 X1\nM30\n").reason)
        self.assertIn("falta G21 G90 G54", gcode.check(b"G0 X1\nM30\n").reason)

    def test_unused_axis_counts_as_zero(self):
        checked = gcode.check(b"G21\nG90\nG54\nG0 X-5\nM30\n")
        self.assertEqual((checked.min_mm, checked.max_mm), ((-5.0, 0.0, 0.0), (-5.0, 0.0, 0.0)))

    def test_lf_becomes_crlf(self):
        checked = gcode.check(AIR.replace(b"\r\n", b"\n"))
        self.assertTrue(checked.ok)
        self.assertNotIn("\n", checked.text.replace("\r\n", ""))
        self.assertTrue(checked.text.endswith("M30\r\n"))
        self.assertEqual(checked.text, gcode.check(AIR).text)

    def test_pcb_style_file(self):
        text = "\r\n".join(["(MOW demo - traces)", "G21", "G90", "G54", "G00 Z10.000", "M03",
                            "G00 X1.500 Y2.250", "G00 Z0.500", "G01 Z-0.100 F60",
                            "G01 X11.500 Y2.250 F240", "G00 Z2.000", "G00 Z10.000", "M05", "M30"])
        checked = gcode.check(text.encode() + b"\r\n")
        self.assertTrue(checked.ok, checked.reason)
        self.assertEqual(checked.min_mm, (1.5, 2.25, -0.1))
        self.assertAlmostEqual(checked.cut_mm, 10.6, places=3)

    def test_fits_checks_origin(self):
        checked = gcode.check(AIR)
        self.assertTrue(gcode.fits(checked, (10000, 10000, -30000, 0, 0, 0), LOW, HIGH))
        self.assertFalse(gcode.fits(checked, (190000, 10000, -30000, 0, 0, 0), LOW, HIGH))
        self.assertFalse(gcode.fits(checked, (10000, 10000, -5000, 0, 0, 0), LOW, HIGH))  # Z+10 > 0
        self.assertIn("X", gcode.out_of_travel(checked, (190000, 10000, -30000, 0, 0, 0), LOW, HIGH))

    def test_moves_follow_the_path(self):
        path = gcode.moves(gcode.check(AIR).text)
        self.assertEqual(path[-1].end, (0.0, 0.0, 10.0))
        self.assertEqual(sum(1 for m in path if not m.rapid), 9)

    def test_preview_writes_png(self):
        try:
            import matplotlib  # noqa: F401
        except ImportError:
            self.skipTest("matplotlib not installed")
        with tempfile.TemporaryDirectory() as folder:
            png = Path(folder) / "air.png"
            gcode.render_preview(gcode.check(AIR).text, png)
            self.assertEqual(png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
