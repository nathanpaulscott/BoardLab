"""Check geometric shortcuts independently of table formatting and Qt."""

import unittest
from copy import deepcopy

from boardlab.application import BoardLabApplication
from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.model.board import Board
from boardlab.model.curve_fitting import FitOptions, fit, residuals, smoothing_weight
from boardlab.model.entities import APEX, BASE, DECK, SIDE, TOP
from boardlab.model.guide_sampling import maximum, ordinate
from boardlab.model.guides import BOTH, LOWER, UPPER, shared_point
from boardlab.model.measurements import stringer
from boardlab.units import Units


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

        guides = BoardLabApplication(initial_board=b).guides
        self.assertTrue(guides.place(LOWER, 14 + 12j))
        self.assertTrue(guides.place(UPPER, 18 + 23j))
        self.assertEqual(guides.shared(), 16 + 23j)
        self.assertFalse(guides.place(LOWER, 17 + 31j))
        self.assertEqual(guides.points(LOWER), (14 + 12j, 16 + 23j))

    def test_key_anchors_required_before_preview_or_direct_fit(self):
        b = Board()
        app = BoardLabApplication(initial_board=b)
        for view, target in ((TOP, APEX), (SIDE, BASE), (SIDE, DECK)):
            opt = FitOptions(view, target, 2)
            app.guides.select_target(view, target)
            app.guides.replace(view, (1j, 100 + 12j, b.length - 0.01 + 5j))
            with self.assertRaisesRegex(ValueError, "Nose"):
                app.fitting.start(opt)
            with self.assertRaisesRegex(ValueError, "Nose"):
                fit(b, opt)
            app.guides.replace(view, (0.01 + 1j, b.length + 5j))
            with self.assertRaisesRegex(ValueError, "Tail"):
                fit(b, opt)
        section = b.slices[2]
        app.guides.place(UPPER, section.points[APEX].p)
        for key, name in ((UPPER, DECK), (LOWER, BASE)):
            opt = FitOptions(key, "", 2)
            app.guides.replace(key, (section.points[name].p + 1j, app.guides.shared()))
            with self.assertRaisesRegex(ValueError, name):
                fit(b, opt)
            app.guides.place(key, 0j, 0)
            self.assertEqual(opt.anchor_error(b), "")

    def test_shared_row_exchange_and_single_fit_weight(self):
        b = Board()
        g = BoardLabApplication(initial_board=b).guides
        point = b.slices[2].points[APEX].p + 2j
        g.place(UPPER, point)
        options = FitOptions(BOTH, "", 2, 0)
        with self.assertRaisesRegex(ValueError, "Stringer top, Stringer bottom"):
            fit(b, options)
        for key in (UPPER, LOWER):
            self.assertEqual(residuals(b, FitOptions(key, "", 2))[key][0], -2j)
        g.place(LOWER, b.slices[2].points[BASE].p)
        with self.assertRaisesRegex(ValueError, "Stringer top"):
            fit(b, options)
        g.place(UPPER, b.slices[2].points[DECK].p)
        self.assertEqual(sum(map(len, residuals(b, options).values())), 3)
        candidate = fit(b, options)
        self.assertAlmostEqual(candidate.slices[2].points[APEX].p, point, places=6)
        data = save_s3dx(candidate)
        restored, _, warning = load_s3dx(data)
        self.assertIsNone(warning)
        self.assertEqual(shared_point(restored.slices[2]), point)
        self.assertEqual(save_s3dx(restored), data)
        csv = g.export_csv(Units(), UPPER, [0, 1])
        g.replace(LOWER, ())
        self.assertEqual(g.points(UPPER), (b.slices[2].points[DECK].p,))
        g.import_csv(csv, UPPER, Units())
        self.assertAlmostEqual(g.shared(), point)
        g.travel()
        self.assertEqual(g.points(UPPER), (b.slices[2].points[DECK].p,))
        self.assertFalse(g.points(LOWER))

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
