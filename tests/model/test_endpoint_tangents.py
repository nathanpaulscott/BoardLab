"""One-arm tangent modes, legacy records and passive stringer spans."""

from copy import deepcopy
from unittest import TestCase

from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.io.shape3d import load_shape
from boardlab.model.bezier import value
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from tests.fixtures import LEGACY_BOARD


class EndpointTests(TestCase):
    def test_top_and_side_endpoints(self):
        for view, name in ((TOP, APEX), (SIDE, DECK), (SIDE, BASE), (TOP, "Rail"), (SIDE, "Rail")):
            axis = "Vertical" if view == TOP else "Horizontal"
            forbidden = "Horizontal" if view == TOP else "Vertical"
            for end, part in ((0, "outgoing"), (-1, "incoming")):
                with self.subTest(view=view, name=name, end=end):
                    board = Board()
                    if name == "Rail":
                        board.set_projection_editable(name, view, True)
                    curve = board.curve(name, view)
                    i = end % len(curve)
                    key = view, name, i
                    point = curve[i]
                    old = deepcopy(curve)
                    for invalid in ("Continuous", forbidden, "Fixed angle", "Passive"):
                        with self.assertRaises(ValueError):
                            board.change(key, "mode", invalid)
                    self.assertEqual(curve, old)
                    board.change(key, "mode", axis)
                    arm = getattr(point, part)
                    self.assertEqual(arm.real if view == TOP else arm.imag, 0)
                    self.assertAlmostEqual(abs(getattr(point, part)), abs(getattr(old[i], part)))
                    delta = complex(9 if not end else -9, 23)
                    board.change(key, part, point.p + delta)
                    self.assertAlmostEqual(getattr(point, part), 23j if view == TOP else delta.real)
                    board.change(key, "mode", "Angular")
                    board.change(key, part, point.p + delta)
                    self.assertAlmostEqual(getattr(point, part), delta)
                    self.assertEqual(point.p, old[i].p)
                    self.assertIsNone(point.incoming if not end else point.outgoing)

    def test_legacy_endpoints_show_their_editable_modes(self):
        board = Board()
        curve = board.curve(DECK, SIDE)
        for mode in ("Vertical", "Continuous", "Fixed angle"):
            point = curve[0]
            point.mode, point.direction, point.outgoing = mode, 1j, 12j
            old = deepcopy(point)
            self.assertEqual(board.point_rules(SIDE, DECK, 0).mode, "Angular")
            self.assertEqual(point, old)
            key = SIDE, DECK, 0
            board.change(key, "mode", "Angular")
            self.assertEqual(point, old)
            board.change(key, "outgoing", point.at("outgoing") + 2 + 1j, baseline=old)
            self.assertAlmostEqual(point.outgoing, old.outgoing + 2 + 1j)
            board.change(key, "outgoing", old.at("outgoing"), baseline=old)
            self.assertEqual(point, old)

    def test_endpoint_axes_round_trip(self):
        board = Board()
        board.change((SIDE, DECK, 0), "mode", "Horizontal")
        board.change((TOP, APEX, 0), "mode", "Vertical")
        for standard in (False, True):
            result, _, warning = load_s3dx(save_s3dx(board), standard)
            self.assertIsNone(warning)
            for view, name, mode in ((TOP, APEX, "Vertical"), (SIDE, DECK, "Horizontal")):
                curve = result.curve(name, view)
                self.assertEqual(result.point_rules(view, name, 0).mode, mode)
                self.assertAlmostEqual(curve[0].outgoing, board.curve(name, view)[0].outgoing, 6)

    def test_angular_bottom_over_passive_points_and_round_trip(self):
        board = load_shape(LEGACY_BOARD.read_bytes())
        index = 3
        row = board.slices[index]
        bottom = row.points[BASE]
        anchor, arm = bottom.p, bottom.incoming
        self.assertEqual(bottom.mode, "Angular")
        self.assertNotEqual(arm.imag, 0)
        key = SECTION, BASE, index
        board.change(key, "incoming", bottom.at("incoming") + 2j)
        self.assertAlmostEqual(bottom.incoming, arm + 2j)
        self.assertEqual(bottom.p, anchor)
        for name in ("Bot 1", "Bot 2"):
            point = row.points[name]
            self.assertEqual(point.mode, "Passive")
            self.assertAlmostEqual(value(board.curve(name, SIDE), row.x), point.p.imag)
        for standard in (False, True):
            result, _, warning = load_s3dx(save_s3dx(board), standard)
            self.assertIsNone(warning)
            saved = result.slices[index].points[BASE]
            self.assertEqual(saved.mode, "Angular")
            self.assertAlmostEqual(saved.incoming, bottom.incoming, places=6)
        board.change(key, "mode", "Horizontal")
        self.assertEqual(bottom.incoming, abs(arm + 2j))

    def test_paste_and_insertion_preserve_sloped_stringer_handles(self):
        board = Board()
        source = board.slices[2].points
        for name, part in ((DECK, "outgoing"), (BASE, "incoming")):
            key = SECTION, name, 2
            board.change(key, "mode", "Angular")
            board.change(key, part, source[name].at(part) + 4j)
        board.paste_profile(source, 1)
        preview = board.section_at(1200)
        inserted = board.slices[board.insert_slice(1200)]
        for name, part in ((DECK, "outgoing"), (BASE, "incoming")):
            pasted = board.slices[1].points[name]
            self.assertEqual(pasted.mode, "Angular")
            self.assertGreater(getattr(pasted, part).imag, 0)
            point = inserted.points[name]
            self.assertEqual(point.mode, "Angular")
            self.assertEqual(getattr(point, part), getattr(preview.points[name], part))
            self.assertGreater(getattr(point, part).imag, 0)
