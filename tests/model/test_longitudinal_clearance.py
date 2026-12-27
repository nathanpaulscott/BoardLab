"""Top fits must tolerate an edited station extending beyond the nominal Apex."""

from importlib.util import find_spec
from unittest import TestCase, skipUnless

from boardlab.io.shape3d import load_shape
from boardlab.model.bezier import LongitudinalPoint, cubic, value
from boardlab.model.entities import APEX, SECTION, TOP
from boardlab.model.longitudinal.clearance import limit_to_half_board
from boardlab.model.longitudinal.registry import calculate
from tests.fixtures import LEGACY_BOARD


class LongitudinalClearanceTests(TestCase):
    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_conflicting_tail_anchors(self):
        for edit in ("Rail", APEX):
            board = load_shape(LEGACY_BOARD.read_bytes())
            section = board.slices[1]
            if edit == "Rail":
                board.change((SECTION, "Rail", 1), "anchor", section.points["Rail"].p + 5)
            else:
                tail = board.curve(APEX, TOP)[0]
                board.change((TOP, APEX, 0), "outgoing", tail.p + 40j)
            self.assertGreater(section.points["Rail"].p.real, section.points[APEX].p.real)
            anchors = [p.p for p in board.curve("Rail", TOP)]
            for method in ("solver", "blending", "original"):
                with self.subTest(edit=edit, method=method):
                    points = calculate(board, "Rail", TOP, method)
                    self.assertEqual([p.p for p in points], anchors)
                    for a, b in zip(points, points[1:]):
                        for control in cubic(a, b):
                            self.assertGreaterEqual(control.imag, 0)
                    # The old penalty drove a large reversal across the stringer
                    # about 1.3 mm from the tail, before the first real station.
                    tail = [value(points, section.x * i / 100) for i in range(101)]
                    self.assertEqual(tail, sorted(tail))

    def test_control_limit_preserves_direction_and_angular_handles(self):
        join = LongitudinalPoint(10 + 2j, -3 - 6j, 2 + 4j)
        corner = LongitudinalPoint(20 + 1j, -2 - 4j, 2 + 8j, mode="Angular")
        limit_to_half_board([join, corner])
        self.assertEqual(join.incoming, -1 - 2j)
        self.assertEqual(join.outgoing, 2 + 4j)
        self.assertEqual((corner.incoming, corner.outgoing), (-2 - 4j, 2 + 8j))

    def test_interior_knot_on_the_stringer(self):
        join = LongitudinalPoint(10 + 0j, -3 - 6j, 2 + 4j)
        limit_to_half_board([join])
        self.assertEqual((join.incoming, join.outgoing), (-3, 2))
