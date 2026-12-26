"""Exercise real widget gestures and compare rendering with and without images."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from boardlab.io.s3dx import save_s3dx
from boardlab.model.entities import SECTION, SIDE, TOP
from boardlab.views.image_layer import pick
from boardlab.views.main_window import Editor


class ImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.webp"
        im = QImage(500, 120, QImage.Format_RGB32)
        im.fill(QColor("red"))
        self.assertTrue(im.save(str(self.path)))
        self.e = Editor()
        self.addCleanup(self.e.close)
        self.e.show()
        self.t = self.e.image_tools
        self.m = self.t.model
        self.t.button.click()
        self.d = self.t.dialog
        self.app.processEvents()

    def test_load_toggle_remove(self):
        e = self.e
        e.ghost.load(Path(__file__).resolve().parents[2] / "examples/BoardLab_demo.s3dx")
        raw = save_s3dx(e.board)
        before = {v: c.grab().toImage() for v, c in e.views.items()}
        for v in (TOP, SECTION, SIDE):
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
                self.d.rows[v][3].click()
            self.app.processEvents()
            self.assertEqual(self.m.active, v)
            self.assertNotEqual(before[v], e.views[v].grab().toImage())
        self.d.rows[SIDE][2].click()
        self.assertIsNone(self.m.active)
        QTest.keyClick(e, Qt.Key_Space, Qt.ControlModifier)
        self.assertFalse(self.m.enabled)
        self.assertTrue(e.ghost.visible)
        for v, c in e.views.items():
            self.assertEqual(before[v], c.grab().toImage())
        QTest.keyClick(e, Qt.Key_Space, Qt.ControlModifier)
        self.assertTrue(self.m.displayed(TOP))
        self.assertFalse(self.m.displayed(SIDE))
        QTest.keyClick(e, Qt.Key_Space)
        self.assertFalse(e.ghost.visible)
        self.assertTrue(self.m.enabled)
        self.d.rows[TOP][4].click()
        self.assertNotIn(TOP, self.t.pixels)
        self.assertEqual(len(self.m.layers), 2)
        self.d.clear.click()
        self.assertFalse(self.m.layers)
        self.assertFalse(self.t.pixels)
        self.assertEqual(save_s3dx(e.board), raw)
        self.assertFalse(e.history.past)

    def test_drag_rotate_and_close(self):
        self.t.load(SIDE, self.path)
        self.app.processEvents()
        self.d.fields["angle"][1].stepUp()
        self.assertAlmostEqual(self.m.layers[SIDE].pose.angle, 0.1)
        self.d.fields["angle"][1].setValue(4)
        self.e.prefs.z_factor = 2
        c = self.e.views[SIDE]
        c.fit()
        original = self.m.layers[SIDE].pose
        for handle in (1, -1, 1j, -1j, -1 + 1j, 1 - 1j, -1 - 1j, 1 + 1j, 0j):
            self.assertEqual(pick(c, c.screen(original.point(handle))), handle)
        pos = c.screen(original.center).toPoint()
        delta = QPoint(15, 4)
        QTest.mousePress(c, Qt.LeftButton, pos=pos)
        QTest.mouseMove(c, pos + delta)
        QTest.mouseRelease(c, Qt.LeftButton, pos=pos + delta)
        p = self.m.layers[SIDE].pose
        self.assertAlmostEqual(p.center - original.center, c.world(pos + delta) - c.world(pos))
        QTest.keyClick(c, Qt.Key_Right)
        self.assertAlmostEqual(self.m.layers[SIDE].pose.center, p.center + 1)
        p = self.m.layers[SIDE].pose
        pos = c.screen(p.point(1j)).toPoint()
        QTest.mousePress(c, Qt.LeftButton, pos=pos)
        QTest.mouseRelease(c, Qt.LeftButton, pos=pos - QPoint(0, 11))
        resized = self.m.layers[SIDE].pose
        self.assertGreater(resized.height, p.height)
        self.assertEqual(resized.width, p.width)
        self.assertAlmostEqual(resized.point(-1j), p.point(-1j))
        self.d.close()
        self.assertIsNone(self.m.active)
        self.assertTrue(self.m.displayed(SIDE))
        self.assertFalse(self.e.app.documents.dirty)

    def test_popup_controls_and_canvas_edit_mode(self):
        self.t.load(TOP, self.path)
        self.app.processEvents()
        d = self.d
        self.assertFalse(d.fields["angle"][1].isVisible())
        initial = self.m.layers[TOP].pose
        QTest.mouseClick(d.arrows[1j], Qt.LeftButton)
        self.assertEqual(self.m.layers[TOP].pose.center, initial.center + 1j)
        d.lock.click()
        d.fields["width"][1].setValue(500)
        d.fields["opacity"][1].setValue(55)
        self.assertEqual(self.m.layers[TOP].pose.height, initial.height)
        self.assertEqual(self.m.layers[TOP].opacity, 0.55)
        d.reset_pose()
        self.assertEqual(self.m.layers[TOP].pose, initial)
        d.edit.click()
        self.assertIsNone(self.m.active)
        d.rows[TOP][0].click()
        self.assertEqual(self.m.active, TOP)
        c = self.e.views[TOP]
        pos = c.screen(initial.point(1 + 1j)).toPoint()
        QTest.mousePress(c, Qt.LeftButton, pos=pos)
        QTest.mouseRelease(c, Qt.LeftButton, pos=pos - QPoint(45, 0))
        p = self.m.layers[TOP].pose
        self.assertLess(p.width, initial.width)
        self.assertAlmostEqual(p.width / p.height, initial.width / initial.height)
        self.assertAlmostEqual(p.point(-1 - 1j), initial.point(-1 - 1j))
        QTest.keyClick(c, Qt.Key_Escape)
        self.assertIsNone(self.m.active)
        self.assertFalse(self.e.history.past)
        d.activateWindow()
        self.app.processEvents()
        QTest.keyClick(d, Qt.Key_Space, Qt.ControlModifier)
        self.assertFalse(self.m.enabled)

    def test_slice_and_failed_replacement(self):
        self.t.load(SECTION, self.path)
        self.d.accept()
        p = self.m.layers[SECTION]
        self.e.set_station(1)
        self.e.scan(730)
        self.e.views[SECTION].grab()
        self.e.stop_scan()
        self.assertEqual(p, self.m.layers[SECTION])
        with self.assertRaises(ValueError):
            self.t.load(SECTION, self.path.with_suffix(".missing"))
        self.assertEqual(p, self.m.layers[SECTION])
        self.assertFalse(self.t.pixels[SECTION].isNull())
