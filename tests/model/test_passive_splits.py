"""Insertion and reactivation preserve the displayed cubic and passive siblings."""

from copy import deepcopy
from unittest import TestCase

from boardlab.model.bezier import (
    LongitudinalPoint,
    Point,
    activate_knot,
    cubic,
    insert_knot,
    passive_runs,
    rebuild_run,
    value,
)
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, SECTION, SIDE, TOP


def subdivided(parameters):
    points = [
        Point(20 + 8j, outgoing=10 - 9j),
        *(Point(0j, mode="Passive", passive_u=u) for u in parameters),
        Point(0j, incoming=11 + 3j),
    ]
    rebuild_run(points, 0, len(points) - 1)
    return points


class PassiveSplits(TestCase):
    def test_inserting_on_each_subspan_matches_reactivation(self):
        params = [0.2, 0.7]
        for i, (start, end) in enumerate(((0, 0.2), (0.2, 0.7), (0.7, 1))):
            with self.subTest(i=i):
                active = subdivided(params)
                new = insert_knot(active, i, 0.4)
                self.assertIs(new, active[i + 1])
                target = start + (end - start) * 0.4
                expected = subdivided(params[:i] + [target] + params[i:])
                activate_knot(expected, i + 1)
                for a, b in zip(active, expected, strict=True):
                    self.assertEqual(a.mode, b.mode)
                    for attr in (
                        "p",
                        "incoming",
                        "outgoing",
                        "split_incoming",
                        "split_outgoing",
                        "passive_u",
                    ):
                        self.assertAlmostEqual(getattr(a, attr), getattr(b, attr), places=11)

    def test_slice_insertion_keeps_imported_precision_and_siblings(self):
        board = Board()
        board.insert_longitudinal_curve("Rail", "Inside", 0.2)
        board.insert_longitudinal_curve("Inside", "Outside", 0.6)
        for i in range(len(board.slices)):
            for name in ("Inside", "Outside"):
                board.change((SECTION, name, i), "mode", "Passive")
        # A rounded file can have subspan controls slightly off the exact parent.
        points = board.slices[2].points
        points["Inside"].split_outgoing += 0.000003j
        points["Outside"].split_outgoing -= 0.000002j
        unchanged = cubic(points["Outside"], points[BASE])
        p, q, r, s = cubic(points["Inside"], points["Outside"])
        board.insert_longitudinal_curve("Inside", "Channel", 0.5)
        self.assertAlmostEqual(points["Channel"].p, (p + 3 * q + 3 * r + s) / 8, places=11)
        self.assertEqual(cubic(points["Outside"], points[BASE]), unchanged)
        for section in board.slices:
            self.assertEqual(section.points["Inside"].mode, "Passive")
            self.assertEqual(section.points["Outside"].mode, "Passive")
            self.assertEqual(section.points["Channel"].mode, "Continuous")

    def test_projection_insertion_with_passive_siblings(self):
        for name, view in ((APEX, TOP), (BASE, SIDE)):
            with self.subTest(view=view):
                board = Board()
                points = board.curve(name, view)
                before = deepcopy(points)
                for x in (200, 700):
                    index = board.insert_projection_knot(name, view, x)
                    board.change((view, name, index), "mode", "Passive")
                index = board.insert_projection_knot(name, view, 414)
                self.assertEqual(index, 2)
                self.assertIsInstance(points[index], LongitudinalPoint)
                self.assertEqual(points[index].p.real, 414)
                self.assertEqual(list(passive_runs(points)), [(0, 2), (2, 4)])
                for x in range(0, 950, 5):
                    self.assertAlmostEqual(value(points, x), value(before, x), places=8)
