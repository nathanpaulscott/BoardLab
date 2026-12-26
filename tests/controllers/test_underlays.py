"""Physical image transformations do not depend on Qt, the camera or board history."""

from pathlib import Path
from unittest import TestCase

from boardlab.application import BoardLabApplication
from boardlab.controllers.underlays import Placement, fit_image
from boardlab.model.entities import BASE, SECTION, SIDE, TOP
from boardlab.model.geometry import section_extents


class PlacementTests(TestCase):
    def test_fit(self):
        board = BoardLabApplication().document.board
        for view in (TOP, SIDE):
            pose = fit_image(board, 3, view, 8)
            self.assertEqual(pose.point(-1).real, 0)
            self.assertEqual(pose.point(1).real, board.length)
            self.assertEqual(pose.width / pose.height, 8)
            self.assertEqual(pose.center.imag if view == TOP else pose.point(-1j).imag, 0)
        p = fit_image(board, 3, SECTION, 4)
        section = board.slices[3]
        self.assertEqual(p.width, section_extents(section).half_width * 2)
        self.assertAlmostEqual(p.point(-1j).imag, section.points[BASE].p.imag)

    def test_all_handles_keep_opposite_anchor(self):
        for angle in (0, 5, 90, -157):
            pose = Placement(400 + 55j, 700, 100, angle)
            for handle in (1, -1, 1j, -1j, 1 + 1j, 1 - 1j, -1 + 1j, -1 - 1j):
                moved = pose.dragged(handle, pose.axis * handle * 40)
                self.assertAlmostEqual(moved.point(-handle), pose.point(-handle))
                if not handle.real:
                    self.assertEqual(moved.width, pose.width)
                elif not handle.imag:
                    self.assertEqual(moved.height, pose.height)
                else:
                    self.assertAlmostEqual(moved.width / moved.height, 7)
                tiny = pose.dragged(handle, -10000 * pose.axis * handle)
                self.assertGreater(min(tiny.width, tiny.height), 0)

    def test_session_and_cancel(self):
        a = BoardLabApplication()
        m = a.images
        for v in (TOP, SECTION, SIDE):
            m.install(v, Path("a.png"), 2, a.document.board, 3)
        original = m.layers.copy()
        m.begin(1, 10)
        m.move(60)
        m.move(110)
        self.assertAlmostEqual(m.layers[SIDE].pose.width, original[SIDE].pose.width + 100)
        m.escape()
        self.assertEqual(m.layers, original)
        with self.assertRaises(ValueError):
            m.adjust(TOP, "angle", 12)
        m.adjust(SIDE, "angle", 12)
        m.adjust(SIDE, "width", 100)
        self.assertEqual(m.layers[SIDE].pose.height, 50)
        m.adjust(SIDE, "locked", False)
        m.adjust(SIDE, "height", 65)
        self.assertEqual(m.layers[SIDE].pose.width, 100)
        self.assertEqual(m.layers[TOP], original[TOP])
        self.assertEqual(m.layers[SECTION], original[SECTION])
        self.assertFalse(a.history.past)
        self.assertFalse(a.documents.dirty)
        current = m.layers.copy()
        a.documents.open(Path(__file__).resolve().parents[2] / "examples/BoardLab_demo.s3dx")
        self.assertEqual(m.layers, current)
