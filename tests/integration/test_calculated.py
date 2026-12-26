"""Numerical invariants and offscreen integration for read-only overlays."""

import os
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from boardlab.io.s3dx import save_s3dx
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from boardlab.model.geometry import section_extents
from boardlab.model.measurements import stringer
from boardlab.views.main_window import Editor


class CalculatedTests(unittest.TestCase):
    def test_interior_extrema(self):
        # This cubic has Y=12t(1-t), Z=6t(1-t)(1-2t).
        # The widest point is internal and the two Z extrema are elsewhere.
        section = Board().slices[2]
        for point in section.curve:
            point.p = 0j
            point.incoming = point.outgoing = 0j
        section.points[DECK].outgoing = 4 + 2j
        section.points["Deck 1"].incoming = 4 - 2j
        result = section_extents(section)
        self.assertAlmostEqual(result.half_width, 3)
        self.assertAlmostEqual(result.apex_z, 0)
        self.assertAlmostEqual(result.top_z, 1 / (3**0.5))
        self.assertAlmostEqual(result.bottom_z, -1 / (3**0.5))

    def test_width_and_height_share_the_widest_point(self):
        b = Board()
        s = b.slices[2]
        s.points["Rail"].p = 400 + 7j
        s.points["Rail"].incoming = s.points["Rail"].outgoing = 0j
        result = section_extents(s)
        self.assertEqual(result.half_width, 400)
        self.assertEqual(result.apex_z, 7)

    def test_developed_axis_and_purity(self):
        b = Board()
        b.insert_slice(713)
        before = save_s3dx(b)
        paths = b.calculated_curves(80)
        self.assertTrue({s.x for s in b.slices} <= {p.x for p in paths.outline})
        self.assertGreater(paths.developed_outline[-1].x, b.length)
        for p, d in zip(paths.outline, paths.developed_outline, strict=True):
            self.assertAlmostEqual(d.x, stringer(b).distance(p.x))
            self.assertEqual(p.y, d.y)
        self.assertEqual(save_s3dx(b), before)
        self.assertEqual(paths.outline[-1].x, b.length)

    def test_profile_not_stringer(self):
        s = Board().slices[2]
        s.points["Rail"].p = 210 - 9j
        e = section_extents(s)
        self.assertLessEqual(e.bottom_z, -9)
        self.assertLess(e.bottom_z, s.points[BASE].p.imag)


class OverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait_for_paths(self, e):
        for _ in range(500):
            if e.calculated.paths is not None:
                return e.calculated.paths
            QTest.qWait(10)
        self.fail("Calculation timeout")

    def test_overlay_and_undo(self):
        with TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / "test.ini"), QSettings.IniFormat)
            e = Editor(settings)
            e.show()
            self.app.processEvents()
            panel = e.calculated
            before = e.files.state()
            hits = deepcopy(e.views[TOP].hits)
            self.assertFalse(panel.timer.isActive())
            for box in panel.boxes.values():
                self.assertFalse(box.isChecked())
                box.click()
            original = self.wait_for_paths(e)
            e.grab()
            self.assertEqual(e.views[TOP].hits, hits)
            self.assertEqual(e.files.state(), before)
            self.assertFalse(e.past)
            self.assertEqual(len(panel.visible_keys(TOP)), 2)
            self.assertEqual(len(panel.visible_keys(SIDE)), 3)
            self.assertFalse(panel.visible_keys(SECTION))
            key = (TOP, APEX, 1)
            e.editing.move_control_point(key, "anchor", 930 + 280j)
            self.assertIsNone(panel.paths)
            self.assertNotEqual(self.wait_for_paths(e).outline, original.outline)
            e.travel(False)
            self.assertEqual(self.wait_for_paths(e), original)
            for box in panel.boxes.values():
                box.click()
            self.assertIsNone(panel.paths)
            self.assertFalse(panel.timer.isActive())
            e.close()
