"""End-to-end Superset regression and quadrature checks."""

from copy import deepcopy
from importlib.util import find_spec
from unittest import TestCase, skipUnless
from unittest.mock import patch
from xml.etree import ElementTree as ET

from boardlab.io.shape3d import load_shape, parse
from boardlab.model.bezier import value
from boardlab.model.board import Board
from boardlab.model.entities import APEX, TOP
from boardlab.model.longitudinal.registry import calculate, fit_projection
from tests.fixtures import LEGACY_BOARD


def slice_driven_board():
    """Keep only the permanent longitudinal references in a stable test input."""
    root = parse(LEGACY_BOARD.read_bytes())
    board = root.find("Board")
    for node in list(board):
        if node.tag.startswith("curveDef") and node.findtext("BezierDef/Edited") == "0":
            board.remove(node)
    return load_shape(ET.tostring(root))


@skipUnless(find_spec("scipy"), "Superset requires SciPy")
class SupersetTests(TestCase):
    def test_slice_two_incoming_curvature(self):
        b = slice_driven_board()
        slices = deepcopy(b.slices)
        outline = deepcopy(b.curve(APEX, TOP))
        inner = calculate(b, "Bot 1", TOP, "solver")
        points = calculate(b, "Bot 2", TOP, "solver")
        tail, join = points[:2]
        self.assertEqual([p.p for p in points], list(b.samples("Bot 2", TOP)))
        self.assertEqual(join.mode, "Continuous")
        self.assertAlmostEqual((join.incoming.conjugate() * join.outgoing).imag, 0)
        self.assertGreater(tail.outgoing.imag, 0)
        # A continuous join can still hide a curvature spike. Evaluate the
        # actual incoming cubic at its endpoint, without the solver's grid.
        tangent = -join.incoming
        offset = tail.p + tail.outgoing - join.p
        curvature = 2 * abs((tangent.conjugate() * offset).imag) / (3 * abs(tangent) ** 3)
        self.assertLess(curvature * join.p.real, 1)
        widths = []
        for i in range(101):
            x = i * join.p.real / 100
            y = value(points, x)
            widths.append(y)
            self.assertGreater(y, value(inner, x))
            self.assertLess(y, value(outline, x))
        self.assertEqual(widths, sorted(widths))
        self.assertEqual(slices, b.slices)
        self.assertEqual(outline, b.curve(APEX, TOP))

    def test_stable_projection_does_not_repeat_optimisation(self):
        from boardlab.model.longitudinal import solver

        board = Board()
        with patch.object(solver, "least_squares", wraps=solver.least_squares) as optimise:
            calculate(board, "Rail", TOP, "solver")
        self.assertEqual(optimise.call_count, 1)

    def test_error_check_ignores_negligible_terms_and_scales_with_board(self):
        import numpy as np

        from boardlab.model.longitudinal.curvature import unresolved

        for factor in (0.5, 1, 2):
            sample = factor * np.array([0.01, 10.0, 2.0])
            audit = factor * np.array([0.02, 10.0, 7.0])
            np.testing.assert_array_equal(
                unresolved(sample, audit, 1800 * factor), [False, False, True]
            )

    def test_adaptive_rule_preserves_integral(self):
        import numpy as np

        from boardlab.model.longitudinal.curvature import quadrature

        x, weights = quadrature(48, np.array([False, True]))
        self.assertLess(x[1, 0], x[0, 0])
        self.assertGreater(x[1, -1], x[0, -1])
        for power in (0, 1, 2, 3):
            # The solver uses Gauss weights on [-1, 1] for both rules.
            np.testing.assert_allclose(
                np.sum(weights * x**power, axis=1), 2 / (power + 1), rtol=1e-12
            )

    def test_unresolved_retry_falls_back_without_moving_anchors(self):
        import numpy as np

        from boardlab.model.longitudinal import solver

        b = Board()
        original = calculate(b, "Deck 1", TOP, "original")
        warnings = []
        with (
            patch.object(solver, "unresolved", side_effect=lambda s, *_: np.ones_like(s, bool)),
            patch.object(solver, "least_squares", wraps=solver.least_squares) as optimise,
        ):
            fit_projection(b, "Deck 1", TOP, "solver", warnings=warnings)
        self.assertEqual(optimise.call_count, 2)
        self.assertIn("used Original", warnings[0])
        self.assertEqual(b.curve("Deck 1", TOP), original)
