import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from boardlab.application import BoardLabApplication
from boardlab.io.s3dx import save_s3dx
from boardlab.model.bezier import value
from boardlab.model.curve_fitting import (
    FitOptions,
    Variables,
    controls,
    evaluate,
    fairness,
    fit,
    residuals,
    statistics,
    surface_points,
)
from boardlab.model.entities import APEX, BASE, DECK, SIDE, TOP
from boardlab.model.guides import BOTH, LOWER, UPPER
from boardlab.views.main_window import Editor
from tests.fixtures import LEGACY_BOARD


class Solver(unittest.TestCase):
    def setUp(self):
        with patch("boardlab.controllers.document.DEFAULT_BOARD", LEGACY_BOARD):
            self.a = BoardLabApplication()
        self.b = self.a.document.board

    def test_rocker_preview_apply_exact_undo(self):
        b = self.b
        b.guides[SIDE] = tuple(
            complex(x, value(b.curve(BASE, SIDE), x) + 4 * np.sin(x / 500))
            for x in (*range(0, 1801, 100), b.length)
        )
        original = save_s3dx(b)
        o = FitOptions(SIDE, BASE, 3)
        f = self.a.fitting
        rev, board = f.start(o)
        result = fit(board, o)
        self.assertTrue(f.receive(rev, result))
        self.assertEqual(original, save_s3dx(b))
        self.assertLess(statistics(residuals(result, o))[0], 0.25)
        self.assertEqual([p.p.real for p in o.chain(b)], [p.p.real for p in o.chain(result)])
        for s in result.slices:
            self.assertAlmostEqual(s.points[BASE].p.imag, value(o.chain(result), s.x))
        f.apply()
        self.assertEqual(len(self.a.history.past), 1)
        saved = save_s3dx(self.a.document.board)
        self.assertNotEqual(original, saved)
        self.a.history.undo()
        self.assertEqual(original, save_s3dx(self.a.document.board))
        self.a.history.redo()
        self.assertEqual(saved, save_s3dx(self.a.document.board))
        rev, board = f.start(o)
        self.a.guides.replace(SIDE, (1j, 2j))
        self.assertFalse(f.receive(rev, result))
        with self.assertRaises(ValueError):
            f.apply()

    def test_side_fit_uses_requested_target_even_when_inactive(self):
        b, g = self.b, self.a.guides
        for name, offset in ((BASE, -1), (DECK, 2)):
            g.select_target(SIDE, name)
            curve = b.curve(name, SIDE)
            points = tuple(
                complex(x, value(curve, x) + offset) for x in np.linspace(0, b.length, 21)
            )
            g.replace(SIDE, points)
        for name, other in ((BASE, DECK), (DECK, BASE)):
            g.select_target(SIDE, other)
            options = FitOptions(SIDE, name, 3, 0)
            fitted = fit(b, options)
            self.assertLess(statistics(residuals(fitted, options))[1], 0.001)
            self.assertEqual(fitted.curve(other, SIDE), b.curve(other, SIDE))
            self.assertEqual(fitted.guides, b.guides)

    def test_top_smoothing_and_locks(self):
        b = self.b
        pts = b.curve(APEX, TOP)
        b.guides[TOP] = tuple(
            complex(x, value(pts, x) + (-1) ** i * 3) for i, x in enumerate(range(100, 1801, 150))
        )
        b.guides[TOP] += (pts[0].p, pts[-1].p)
        smooth = []
        for weight in [0, 2]:
            opt = FitOptions(TOP, APEX, 3, smoothing=weight)
            board = fit(b, opt)
            chain = opt.chain(board)
            for j in (0, -1):
                self.assertEqual(chain[j].p.real, pts[j].p.real)
                self.assertEqual(board.slices[j].points[APEX].p.real, chain[j].p.imag)
            smooth.append(np.linalg.norm(fairness(chain)))
            save_s3dx(board)
        self.assertLess(smooth[1], smooth[0])
        b.set_projection_editable("Rail", TOP, True)
        with self.assertRaises(ValueError):
            fit(b, FitOptions(TOP, "Rail", 3))
        b.guides[TOP] = (0j, 99999 + 2j)
        with self.assertRaises(ValueError):
            fit(b, opt)

    def test_slice_shared_apex_and_passive_runs(self):
        b = self.b
        original = b.slices[3].curve
        for key in (UPPER, LOWER):
            c = controls(surface_points(original, b, key))
            samples = evaluate(c, np.linspace(0, 1, 6)[:, None]).T.ravel()
            b.slices[3].guides[key] = tuple(p + 1j if p.real else p for p in samples)
        for key in (UPPER, LOWER, BOTH):
            opt = FitOptions(key, "", 3)
            board = fit(b, opt)
            pts = board.slices[3].curve
            apex = b.names.index(APEX)
            self.assertEqual([p.p.real for p in pts], [p.p.real for p in original])
            self.assertGreater(pts[apex].p.imag, original[apex].p.imag)
            self.assertEqual((pts[0].p, pts[-1].p), (original[0].p, original[-1].p))
            if key != BOTH:
                self.assertEqual(
                    pts[:apex] if key == LOWER else pts[apex + 1 :],
                    original[:apex] if key == LOWER else original[apex + 1 :],
                )
            expected = [p.mode for p in original]
            if key != LOWER:
                self.assertNotEqual(pts[0].outgoing.imag, 0)
                expected[0] = "Angular"
            self.assertEqual(expected, [p.mode for p in pts])
            variables = Variables(b, opt)
            initial = variables.build(variables.initial)
            self.assertLess(
                statistics(residuals(board, opt))[0], statistics(residuals(b, opt, initial))[0]
            )
            save_s3dx(board)


class GuideWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor()
        self.addCleanup(self.e.close)
        self.e.show()
        self.e.guide_tools.button.click()
        self.d = self.e.guide_tools.dialog
        self.g = self.e.app.guides
        self.app.processEvents()

    def test_table_drag_csv_and_replace(self):
        d = self.d
        t = d.table
        t.item(0, 0).setText("600")
        t.item(0, 1).setText("25")
        self.assertEqual(self.g.points(SIDE), (600 + 25j,))
        self.app.clipboard().setText("200\t45\n900\t15\n1500\t25")
        QTest.keyClick(t, Qt.Key_V, Qt.ControlModifier)
        self.assertEqual(len(self.g.points(SIDE)), 3)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.csv"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                t.csv(True)
            self.assertIn("900.0,,15.0", path.read_text())
            t.replace_text("5,6")
            t.replace_text("2,3\n4,NaN")
            self.assertEqual(self.g.points(SIDE), (5 + 6j,))
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                t.csv(False)
        c = self.e.views[SIDE]
        old = self.g.points(SIDE)
        pos = c.screen(old[1]).toPoint()
        end = pos + QPoint(12, -4)
        QTest.mousePress(c, Qt.LeftButton, pos=pos)
        QTest.mouseMove(c, end)
        QTest.mouseRelease(c, Qt.LeftButton, pos=end)
        changed = self.g.points(SIDE)
        self.assertNotEqual(changed, old)
        self.assertEqual(t.currentRow(), 1)
        QTest.keyClick(c, Qt.Key_Right)
        self.assertAlmostEqual(self.g.points(SIDE)[1], changed[1] + 0.1)
        d.undo.click()
        self.assertEqual(self.g.points(SIDE), changed)
        d.undo.click()
        self.assertEqual(self.g.points(SIDE), old)
        d.accept()
        self.assertFalse(self.e.history.past)
        self.assertEqual(self.g.points(SIDE), old)

    def test_surface_switch_and_stringer_input(self):
        d = self.d
        d.along.click()
        d.table.replace_text("300,40\n500,30")
        self.assertLess(self.g.points(SIDE)[0].real, 300)
        self.assertAlmostEqual(float(d.table.item(0, 0).text()), 300)
        d.choose_key(UPPER)
        d.table.replace_text("0,73\n240,35")
        d.choose_key(LOWER)
        d.table.replace_text("0,1\n200,0")
        d.both.click()
        self.assertEqual(d.fit.options().surface, BOTH)
        old = self.e.station
        self.e.set_station(1)
        self.assertEqual(d.fit.options().station, 1)
        self.assertFalse(self.g.points(UPPER))
        self.assertFalse(self.g.points(LOWER))
        self.e.set_station(old)
        self.assertEqual(self.g.points(UPPER), (73j, 240 + 35j))
        self.assertEqual(self.g.points(LOWER), (1j, 200 + 0j))
        d.choose_key(TOP)
        d.table.replace_text("100,145\n180,160")
        self.assertEqual(len(self.g.visible_sets()), 4)
        d.show_points.click()
        self.assertIn(TOP, self.g.hidden)
        d.show_points.click()
        self.assertNotIn(TOP, self.g.hidden)

    def test_preview_shortcuts(self):
        d = self.d
        d.table.replace_text(
            f"0,60\n300,25\n800,2\n1200,8\n1500,30\n1800,100\n{self.e.board.length},111"
        )
        orig = self.e.app.documents.signature()
        for i in range(2):
            d.fit.preview.click()
            end = time.monotonic() + 15
            while d.fit.busy and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertTrue(d.fit.apply_button.isEnabled(), d.status.text())
            self.assertEqual(self.e.app.documents.signature(), orig)
            if not i:
                d.fit.slider.setValue(40)
                self.assertFalse(d.fit.apply_button.isEnabled())
        d.fit.apply_button.click()
        saved = self.e.app.documents.signature()
        self.assertNotEqual(orig, saved)
        QTest.keyClick(d, Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(self.e.app.documents.signature(), orig)
        QTest.keyClick(d, Qt.Key_Y, Qt.ControlModifier)
        self.assertEqual(self.e.app.documents.signature(), saved)
