"""Uniform model scaling and the independent scale controls."""

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.model.board import Board
from boardlab.model.entities import APEX, SIDE, TOP
from boardlab.model.fins import starter
from boardlab.views.dialogs.scale import ScaleDialog
from boardlab.views.main_window import Editor


class ScaleTests(unittest.TestCase):
    def test_geometry_and_round_trip(self):
        b = Board()
        i = b.insert_projection_knot(APEX, TOP, 402)
        b.change((TOP, APEX, i), "mode", "Passive")
        b.fin_boxes = [starter(b, False), starter(b, True)]
        original = save_s3dx(b)
        d = b.dimensions()
        for k in (0.01, 0.945, 1.125):
            other = b.scaled(k)
            self.assertEqual(other.length, b.length * k)
            for name in b.names:
                self.assertEqual(b.longitudinal[name].id, other.longitudinal[name].id)
                for v in (TOP, SIDE):
                    for p, q in zip(b.knots(name, v), other.knots(name, v)):
                        self.assertEqual(q.passive_u, p.passive_u)
                        self.assertEqual(q.direction, p.direction)
                        for attr in (
                            "p",
                            "incoming",
                            "outgoing",
                            "split_incoming",
                            "split_outgoing",
                        ):
                            z = getattr(p, attr)
                            self.assertEqual(getattr(q, attr), None if z is None else k * z)
            for source, result in zip(b.fin_boxes, other.fin_boxes):
                self.assertEqual(source.toe, result.toe)
                self.assertEqual(source.width * k, result.width)
                self.assertAlmostEqual(source.centre(b) * k, result.centre(other))
            for x in (0, 200, 975, 1460, 1950):
                for p, q in zip(b.section_at(x).curve, other.section_at(k * x).curve):
                    self.assertAlmostEqual(p.p * k, q.p)
            new = other.dimensions()
            self.assertAlmostEqual(d.litres * k**3, new.litres, places=6)
            self.assertAlmostEqual(d.area * k * k, new.area, places=5)
            raw = save_s3dx(other)
            check, _, warning = load_s3dx(raw)
            self.assertIsNone(warning)
            self.assertEqual(check.fin_boxes, other.fin_boxes)
            self.assertEqual(check.longitudinal, other.longitudinal)
            external = load_s3dx(raw, standard_only=True)[0]
            self.assertAlmostEqual(external.length, other.length, places=5)
        self.assertEqual(original, save_s3dx(b))

    def test_invalid_factor(self):
        for k in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                Board().scaled(k)


class ScaleDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor(initial_board=Board())
        self.e.show()
        self.app.processEvents()

    def tearDown(self):
        self.e.files.saved = self.e.files.state()
        self.e.close()
        self.e.deleteLater()
        self.app.processEvents()

    def test_cancel_reset_apply_history(self):
        e = self.e
        original = e.files.state()
        d = ScaleDialog(e)
        self.assertFalse(d.ghost_factor.isEnabled())
        d.board_factor.stepUp()
        self.assertAlmostEqual(e.scale_preview, 1.001)
        d.reject()
        self.assertEqual(e.scale_preview, 1)
        self.assertFalse(e.past)
        g = e.ghost
        g.load(Path(__file__).resolve().parents[2] / "examples/BoardLab_demo.s3dx")
        g.move(TOP, 34 + 7j)
        g.preview_angle(2.3)
        g.finish_angle(True)
        old = g.pitch.pivot
        d = ScaleDialog(e)
        d.show()
        d.ghost_factor.stepDown()
        self.assertEqual(d.ghost_factor.value(), 99.9)
        d.board_factor.setValue(90)
        d.ghost_factor.setValue(120)
        for c in e.views.values():
            c.grab()
        self.assertEqual(original, e.files.state())
        self.assertEqual(g.percent, 100)
        for btn in d.findChildren(QPushButton):
            if btn.text() == "Reset":
                btn.click()
        self.assertEqual(e.scale_preview, 1)
        self.assertEqual(g.preview_ratio, 1)
        d.board_factor.setValue(110)
        d.ghost_factor.setValue(97.25)
        d.accept()
        self.assertEqual(len(e.past), 1)
        self.assertAlmostEqual(e.board.length, 2145)
        self.assertAlmostEqual(g.display_board.length, g.board.length * 0.9725)
        self.assertAlmostEqual(g.pitch.pivot, old * 0.9725)
        self.assertTrue(g.section(500))
        self.assertEqual(g.xyz, (34, 7, 0))
        scaled = e.files.state()
        self.assertNotEqual(original, scaled)
        e.travel(False)
        self.assertEqual(e.files.state(), original)
        self.assertEqual(g.percent, 97.25)
        d = ScaleDialog(e)
        self.assertEqual(d.ghost_factor.value(), 97.25)
        d.ghost_factor.setValue(100)
        d.accept()
        self.assertIs(g.display_board, g.board)
        self.assertEqual(g.pitch.degrees, 2.3)
        self.assertEqual(g.xyz, (34, 7, 0))
        self.assertFalse(e.past)
        e.travel(True)
        self.assertEqual(e.files.state(), scaled)
        d = ScaleDialog(e)
        self.assertEqual(d.board_factor.value(), 100)
        d.accept()
        self.assertEqual(len(e.past), 1)

    def test_enter_applies_typed_percentage(self):
        d = ScaleDialog(self.e)
        d.show()
        self.app.processEvents()
        d.board_factor.selectAll()
        QTest.keyClicks(d.board_factor, "103.25")
        QTest.keyClick(d.board_factor, Qt.Key_Return)
        self.assertAlmostEqual(self.e.board.length, 1950 * 1.0325)
        self.assertEqual(len(self.e.past), 1)

    def test_length_targets_and_precision(self):
        from boardlab.model.measurements import stringer

        e = self.e
        g = e.ghost
        g.load(Path(__file__).resolve().parents[2] / "examples/BoardLab_demo.s3dx")
        g.preview_angle(1.25)
        g.finish_angle(True)
        e.prefs.along_stringer = True
        e.update_units()
        original = e.files.state()
        d = ScaleDialog(e)
        d.show()
        self.app.processEvents()
        for field, text in ((d.board_length, "2000"), (d.ghost_length, "6' 5 3/4\"")):
            field.setFocus()
            field.selectAll()
            QTest.keyClicks(field, text)
        self.assertEqual(e.files.state(), original)
        self.assertAlmostEqual(d.board_length.mm, 2000)
        self.assertAlmostEqual(d.ghost_length.mm, 1974.85)
        self.assertEqual(d.board_factor.value(), round(200000 / stringer(e.board).length, 2))
        self.assertEqual(d.ghost_factor.value(), round(197485 / stringer(g.board).length, 2))
        QTest.keyClick(d.ghost_length, Qt.Key_Return)
        self.assertAlmostEqual(stringer(e.board).length, 2000, places=6)
        self.assertAlmostEqual(stringer(g.display_board).length, 1974.85, places=6)
        self.assertEqual(g.pitch.degrees, 1.25)
        self.assertEqual(len(e.past), 1)
        e.travel(False)
        self.assertEqual(e.files.state(), original)
        d = ScaleDialog(e)
        d.accept()
        self.assertAlmostEqual(stringer(g.display_board).length, 1974.85, places=6)
        self.assertTrue(e.future)

    def test_length_steps_fraction_reset_and_invalid(self):
        from boardlab.units import Units

        e = self.e
        e.prefs.along_stringer = False
        e.prefs.units = Units(3, 16)
        e.update_units()
        d = ScaleDialog(e)
        d.show()
        self.app.processEvents()
        self.assertFalse(d.ghost_length.isEnabled())
        field = d.board_length
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, "77 3/4")
        QTest.keyClick(field, Qt.Key_Up)
        self.assertEqual(field.text(), "77 13/16")
        self.assertAlmostEqual(e.scale_preview, 77.8125 * 25.4 / e.board.length)
        d.board_factor.setValue(105)
        self.assertAlmostEqual(field.mm, 1.05 * e.board.length)
        field.selectAll()
        QTest.keyClicks(field, "0")
        self.assertFalse(d.apply_button.isEnabled())
        next(
            btn
            for btn in d.findChildren(QPushButton)
            if btn.accessibleName() == "Reset Board scale"
        ).click()
        self.assertTrue(d.apply_button.isEnabled())
        self.assertEqual(field.mm, e.board.length)
        d.accept()
        self.assertFalse(e.past)
