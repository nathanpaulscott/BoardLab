"""Removing a control and making it passive must fit the same parent cubic."""

from copy import deepcopy
from unittest import TestCase

import numpy as np

from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.io.shape3d import load_shape
from boardlab.model.bezier import passive_runs, value
from boardlab.model.board import Board
from boardlab.model.curve_fitting import controls, evaluate, nearest_errors
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from tests.fixtures import LEGACY_BOARD


def separation(first, second):
    """Sample both ways in physical mm, independent of split positions and parameters."""
    a, b = controls(first), controls(second)
    t = np.linspace(0, 1, 129)[:, None]
    return max(
        abs(nearest_errors(a, evaluate(b, t).ravel())).max(),
        abs(nearest_errors(b, evaluate(a, t).ravel())).max(),
    )


def sample_run(points):
    """Evaluate the split spans at the same parameters on their common parent."""
    knots = np.array([0, *(p.passive_u for p in points[1:-1]), 1])
    t = np.linspace(0, 1, 129)
    i = np.searchsorted(knots[1:], t)
    return evaluate(controls(points)[i], (t - knots[i]) / (knots[i + 1] - knots[i]))


class PassiveJoinTests(TestCase):
    def test_no_active_neighbour_rejects_both_commands(self):
        for view, name in ((TOP, APEX), (SIDE, DECK), (SIDE, BASE)):
            for left in (False, True):
                b = Board()
                i = b.insert_projection_knot(name, view, 400 if left else 1500)
                curve = b.curve(name, view)
                # Simulate a broken imported run reaching the end of the curve.
                curve[0 if left else -1].mode = "Passive"
                old = deepcopy(curve)
                with self.subTest(view=view, name=name, left=left):
                    self.assertFalse(b.can_remove(view, name, i))
                    with self.assertRaisesRegex(ValueError, "active point on each side"):
                        b.change((view, name, i), "mode", "Passive")
                    with self.assertRaisesRegex(ValueError, "active point on each side"):
                        b.remove_projection_knot(name, view, i)
                    self.assertEqual(curve, old)

    def assert_same_join(self, old, passive, removed):
        """Check the nearest active endpoints and the siblings on either side."""
        self.assertEqual(list(passive_runs(passive)), [(0, 4)])
        self.assertEqual(list(passive_runs(removed)), [(0, 3)])
        for before, kept, deleted, facing, outer in (
            (old[0], passive[0], removed[0], "outgoing", "incoming"),
            (old[-1], passive[-1], removed[-1], "incoming", "outgoing"),
        ):
            self.assertEqual(before.p, kept.p)
            self.assertEqual(before.p, deleted.p)
            self.assertEqual(getattr(before, outer), getattr(kept, outer))
            self.assertEqual(getattr(before, outer), getattr(deleted, outer))
            self.assertAlmostEqual(getattr(kept, facing), getattr(deleted, facing))
        for sibling in (1, -2):
            self.assertAlmostEqual(passive[sibling].p, removed[sibling].p)
            self.assertAlmostEqual(passive[sibling].passive_u, removed[sibling].passive_u)

    def test_projection_join_across_passive_siblings(self):
        for name, view in ((APEX, TOP), (DECK, SIDE)):
            with self.subTest(view=view):
                b = Board()
                for x in (200, 500, 800):
                    b.insert_projection_knot(name, view, x)
                curve = b.curve(name, view)
                b.change((view, name, 2), "anchor", curve[2].p + 9j)
                for x in (350, 650):
                    i = b.insert_projection_knot(name, view, x)
                    b.change((view, name, i), "mode", "Passive")
                old = deepcopy(curve)
                removed = deepcopy(b)
                removed.remove_projection_knot(name, view, 3)
                b.change((view, name, 3), "mode", "Passive")
                other = removed.curve(name, view)
                self.assert_same_join(old[1:6], curve[1:6], other[1:5])
                for p, q in zip(curve, old):
                    self.assertAlmostEqual(p.p.real, q.p.real)
                for x in range(200, 801, 10):
                    self.assertAlmostEqual(value(curve, x), value(other, x))
                kept = deepcopy(curve[1:6])
                b.remove_projection_knot(name, view, 3)
                self.assert_same_join(old[1:6], kept, b.curve(name, view)[1:5])

    def test_slice_join_across_passive_siblings(self):
        b = Board()
        b.insert_longitudinal_curve("Deck 1", "Shoulder", 0.45)
        key = SECTION, "Shoulder", 2
        b.change(key, "anchor", b.slices[2].points["Shoulder"].p + 3j)
        for after, name in (("Deck 1", "Inner"), ("Shoulder", "Outer")):
            b.insert_longitudinal_curve(after, name, 0.4)
            b.change((SECTION, name, 2), "mode", "Passive")
        old = deepcopy(b.slices[2].curve)
        removed = deepcopy(b)
        removed.remove_longitudinal_curve("Shoulder")
        b.change(key, "mode", "Passive")
        kept = deepcopy(b.slices[2].curve[1:6])
        deleted = removed.slices[2].curve[1:5]
        self.assert_same_join(old[1:6], kept, deleted)
        self.assertLess(abs(sample_run(kept) - sample_run(deleted)).max(), 1e-6)
        for design in (removed, b):
            section = design.slices[2]
            for name in ("Inner", "Outer"):
                point = section.points[name].p
                for view, expected in ((TOP, point.real), (SIDE, point.imag)):
                    self.assertAlmostEqual(value(design.curve(name, view), section.x), expected)
        b.remove_longitudinal_curve("Shoulder")
        self.assert_same_join(old[1:6], kept, b.slices[2].curve[1:5])

    def test_nfb_section_fit_preserves_the_profile(self):
        for station in (1, 3):
            for name, start, end in (("Deck 1", DECK, APEX), ("Rail", APEX, BASE)):
                with self.subTest(slice=station + 1, name=name):
                    b = load_shape(LEGACY_BOARD.read_bytes())
                    lo, hi = b.names.index(start), b.names.index(end)
                    section = b.slices[station]
                    old = deepcopy(section.curve[lo : hi + 1])
                    b.change((SECTION, name, station), "mode", "Passive")
                    joined = section.curve[lo : hi + 1]
                    self.assertEqual(list(passive_runs(joined)), [(0, hi - lo)])
                    self.assertNotEqual(joined[0].outgoing, old[0].outgoing)
                    self.assertNotEqual(joined[-1].incoming, old[-1].incoming)
                    self.assertLess(separation(old, joined), 1.5)

    def test_rounded_import_rejoins_after_activating_both_knots(self):
        b = load_shape(LEGACY_BOARD.read_bytes())
        old = deepcopy(b.slices[0].curve)
        # Rounding in the source file can prevent an exact inverse subdivision.
        for mode in ("Continuous", "Passive"):
            for name in ("Bot 1", "Bot 2"):
                b.change((SECTION, name, 0), "mode", mode)
        restored = b.slices[0].curve
        self.assertEqual(list(passive_runs(restored)), list(passive_runs(old)))
        self.assertLess(separation(old, restored), 0.001)

    def test_locked_width_and_passive_run_survive_save(self):
        b = load_shape(LEGACY_BOARD.read_bytes())
        b.set_projection_editable("Bot 2", TOP, True)
        original = b.slices[3].points["Bot 2"].p.real
        b.change((SECTION, "Rail", 3), "mode", "Passive")
        self.assertAlmostEqual(b.slices[3].points["Bot 2"].p.real, original)
        data = save_s3dx(b)
        for standard in (False, True):
            restored, _, warning = load_s3dx(data, standard)
            self.assertIsNone(warning)
            result = restored.slices[3].curve
            self.assertEqual(list(passive_runs(result)), [(2, 6)])
            self.assertLess(separation(b.slices[3].curve, result), 1e-4)
