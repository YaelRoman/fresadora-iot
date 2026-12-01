import unittest

from fresadora.probe import ProbeError, find_surface


class FakeZ:
    def __init__(self, z=-10000, surface=-12345):
        self.z = z
        self.surface = surface
        self.moves = []
        self.shorted = False

    def move(self, target):
        self.moves.append((self.z, target))
        self.z = target

    def now(self):
        return self.z

    def touching(self):
        return self.shorted or self.z <= self.surface


class ProbeTests(unittest.TestCase):
    def test_finds_surface_within_fine_step(self):
        axis = FakeZ()
        surface = find_surface(axis.move, axis.now, axis.touching)
        self.assertTrue(-12355 <= surface <= -12345, surface)
        self.assertEqual(axis.z, surface + 200)          # left above the surface
        self.assertFalse(axis.touching())

    def test_surface_exactly_on_a_coarse_step(self):
        axis = FakeZ(z=-10000, surface=-10300)
        self.assertEqual(find_surface(axis.move, axis.now, axis.touching), -10300)

    def test_no_contact_raises_and_lifts(self):
        axis = FakeZ(surface=-50000)
        with self.assertRaises(ProbeError):
            find_surface(axis.move, axis.now, axis.touching)
        self.assertEqual(axis.z, -10000)
        self.assertGreaterEqual(min(target for _, target in axis.moves), -13000)

    def test_already_touching_raises(self):
        axis = FakeZ()
        axis.shorted = True
        with self.assertRaises(ProbeError):
            find_surface(axis.move, axis.now, axis.touching)
        self.assertEqual(axis.moves, [])

    def test_never_moves_more_than_coarse_per_step(self):
        axis = FakeZ()
        find_surface(axis.move, axis.now, axis.touching)
        down = [start - target for start, target in axis.moves if target < start]
        self.assertTrue(down)
        self.assertLessEqual(max(down), 100)
        self.assertEqual(min(down), 10)

    def test_stuck_contact_after_back_off_raises(self):
        axis = FakeZ()
        original = axis.move

        def move(target):
            original(target)
            if axis.z <= axis.surface:
                axis.shorted = True          # contact never opens again
        with self.assertRaises(ProbeError):
            find_surface(move, axis.now, axis.touching)
        self.assertGreater(axis.z, axis.surface)


if __name__ == "__main__":
    unittest.main()
