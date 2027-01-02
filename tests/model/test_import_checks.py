import unittest

from boardlab.model.board import Board
from boardlab.model.entities import APEX, SIDE, TOP
from boardlab.model.import_checks import geometry_warnings


class ImportChecks(unittest.TestCase):
    def test_coincident_points_only_on_interior_slices(self):
        board = Board()
        for s in (board.slices[0], board.slices[-1]):
            s.points["Rail"].p = s.points[APEX].p
        self.assertEqual(geometry_warnings(board), [])
        for s in board.slices[1:3]:
            s.points["Rail"].p = s.points[APEX].p
        self.assertEqual(geometry_warnings(board), ["Apex and Rail coincide on slices 2, 3."])

    def test_independent_knots_and_reversed_handles(self):
        board = Board()
        curve = board.curve(APEX, TOP)
        curve[1].p = curve[0].p + 0.05
        curve[1].incoming = 1j
        curve[1].outgoing = -2
        board.curve("Rail", SIDE)[1].incoming = 3
        findings = geometry_warnings(board)
        self.assertCountEqual(
            findings,
            [
                "Top Apex points 1 and 2 are 0.05 mm apart in X.",
                "Top Apex point 2 has a left-facing outgoing handle.",
                "Side Rail point 2 has a right-facing incoming handle.",
            ],
        )
