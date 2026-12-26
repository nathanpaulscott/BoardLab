"""Check geometric shortcuts independently of table formatting and Qt."""

import unittest
from copy import deepcopy

from boardlab.application import BoardLabApplication
from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.model.board import Board
from boardlab.model.curve_fitting import smoothing_weight
from boardlab.model.entities import APEX, BASE, SIDE, TOP
from boardlab.model.guide_sampling import maximum, ordinate
from boardlab.model.guides import LOWER, UPPER
from boardlab.model.measurements import stringer


class Sampling(unittest.TestCase):
    def test_smoothing_scale(self):
        weights = [smoothing_weight(n / 100) for n in range(101)]
        self.assertEqual(weights[::50], [0, 0.1, 10000])
        self.assertTrue(all(a < b for a, b in zip(weights, weights[1:])))
        for i in range(1, 91):
            self.assertAlmostEqual(weights[i + 10] / weights[i], 10)
        for bad in (-0.01, 1.01, float("nan")):
            with self.assertRaises(ValueError):
                smoothing_weight(bad)

    def test_folded_surfaces_and_internal_extrema(self):
        # Both surfaces extend beyond the named Apex. The rail line Y=12
        # crosses each twice. Endpoints alone would give a maximum of 10.
        b = Board()
        points = b.slices[2].curve
        for p, pos in zip(points, (40j, 10 + 30j, 10 + 20j, 10 + 10j, 0j)):
            p.p = pos
            p.incoming = p.outgoing = 0j
        points[1].outgoing = points[2].incoming = 8 + 0j
        points[2].outgoing = points[3].incoming = 4 + 0j
        for key, limit, height in ((UPPER, 16, 25), (LOWER, 13, 15)):
            self.assertEqual(maximum(b, key, 2), limit)
            self.assertAlmostEqual(ordinate(b, key, "", 2, limit), height)
            self.assertIsNone(ordinate(b, key, "", 2, limit + 1))
        self.assertGreater(ordinate(b, UPPER, "", 2, 12), 25)
        self.assertLess(ordinate(b, LOWER, "", 2, 12), 15)
        self.assertEqual(ordinate(b, UPPER, "", 2, 0), 40)
        self.assertEqual(ordinate(b, LOWER, "", 2, 0), 0)
        self.assertEqual(ordinate(b, LOWER, "", 2, -12), ordinate(b, LOWER, "", 2, 12))

    def test_projected_ends_and_outside(self):
        b = Board()
        for key, target in ((TOP, APEX), (SIDE, BASE)):
            self.assertEqual(maximum(b, key, 2), b.length)
            for p in b.curve(target, key):
                self.assertEqual(ordinate(b, key, target, 2, p.p.real), p.p.imag)
            for outside in (-1, b.length + 1):
                self.assertIsNone(ordinate(b, key, target, 2, outside))

    def test_ruler_history_and_native_storage(self):
        app = BoardLabApplication()
        b = app.document.board
        data = (0j, 900.01234567 + 21j, 1500 + 1j)
        g = app.guides
        g.replace(TOP, data)
        g.replace(SIDE, data)
        before = deepcopy(b.slices)
        g.change_ruler(SIDE, True, keep_values=True)
        moved = g.points(SIDE)
        self.assertEqual(g.points(TOP), data)
        self.assertEqual(moved[1].real, stringer(b).projected(data[1].real))
        self.assertEqual(moved[1].imag, data[1].imag)
        self.assertEqual(load_s3dx(save_s3dx(b))[0].guides, b.guides)
        g.travel()
        self.assertEqual(g.points(SIDE), data)
        self.assertFalse(g.along[SIDE])
        g.travel(True)
        self.assertEqual(g.points(SIDE), moved)
        self.assertTrue(g.along[SIDE])
        g.change_ruler(SIDE, False, keep_values=True)
        self.assertAlmostEqual(g.points(SIDE)[1], data[1])
        self.assertEqual(before, b.slices)
        self.assertFalse(app.history.past)
