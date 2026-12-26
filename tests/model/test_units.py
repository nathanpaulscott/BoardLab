import unittest

from boardlab.units import Units


class UnitTests(unittest.TestCase):
    def test_board_length_dual_units(self):
        for kind, primary in enumerate(("1974.85 mm", "197.485 cm", "77.75 in", "77 3/4 in")):
            self.assertEqual(Units(kind).board_length(1974.85), primary + " (6′ 5 3/4″)")
        self.assertEqual(Units(2).board_length(78 * 25.4), "78 in (6′ 6″)")
        self.assertTrue(Units(0, 8).board_length(71.98 * 25.4).endswith("(6′ 0″)"))
        self.assertTrue(Units(0, 64).board_length(72.125 * 25.4).endswith("(6′ 1/8″)"))

    def test_stringer_distance(self):
        from math import asinh, sqrt

        from boardlab.model.measurements import Stringer

        # Exact parabola (300t, 300t²) encoded as a cubic.
        curve = Stringer([(0j, 100 + 0j, 200 + 100j, 300 + 300j)])
        for i in range(101):
            t = i / 100
            d = 150 * t * sqrt(1 + 4 * t * t) + 75 * asinh(2 * t)
            self.assertAlmostEqual(curve.distance(300 * t), d, places=7)
            self.assertAlmostEqual(curve.projected(d), 300 * t, places=7)
        for x in (-40, 0, 300, 360):
            self.assertAlmostEqual(curve.projected(curve.distance(x)), x)
        # Two linear spans, the second with zero endpoint speeds.
        angled = Stringer([(0, 1 + 2j, 2 + 4j, 3 + 6j), (3 + 6j, 3 + 6j, 6 + 2j, 6 + 2j)])
        self.assertAlmostEqual(angled.length, sqrt(45) + 5)
        self.assertAlmostEqual(angled.projected(sqrt(45) + 2.5), 4.5)

    def test_fractions(self):
        u = Units(3, 64)
        self.assertEqual(u.show(25.3999), "1")
        self.assertEqual(u.show(-25.4 * 1.125), "-1 1/8")
        self.assertAlmostEqual(u.read('-1-1/8"'), -28.575)
        self.assertEqual(u.read("1/2"), 12.7)
        self.assertEqual(Units(1).read("10"), 100)
        self.assertAlmostEqual(Units(2).read("1.5"), 38.1)
        for text in ("nan", "inf", "1/0", "3 5/", "1/2/3"):
            with self.assertRaises(ValueError):
                u.read(text)


if __name__ == "__main__":
    unittest.main()
