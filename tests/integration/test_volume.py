"""Analytical reference and Qt volume regression tests."""

import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from boardlab.model.bezier import ControlPoint
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, SECTION, TOP
from boardlab.model.geometry import dimensions
from boardlab.views.dialogs.volume import fitted_profile
from boardlab.views.main_window import Editor


class VolumeTests(unittest.TestCase):
    def test_tapered_prism(self):
        # 2 m long, 50 mm thick, width tapers linearly from 600 to 200 mm.
        names = [DECK, APEX, "Rail", BASE]

        def section_at(x):
            w = 300 - x / 10
            points = [50j, w + 50j, w, 0j]
            return SimpleNamespace(points=dict(zip(names, map(ControlPoint, points))))

        d = dimensions(SimpleNamespace(length=2000, names=names, section_at=section_at))
        self.assertAlmostEqual(d.litres, 40)
        self.assertEqual(len(d.volume_bins), 240)
        for q, expected in enumerate((13.75, 11.25, 8.75, 6.25)):
            self.assertAlmostEqual(d.quarter_litres[q], expected)
        self.assertAlmostEqual(sum(d.volume_bins[:120]) / 1e6, 25)
        self.assertAlmostEqual(sum(d.volume_bins[120:]) / 1e6, 15)

    def test_fitted_profile(self):
        path = fitted_profile([0, 1, 1, 0, 0.25], QRectF(0, 0, 500, 100), 1)
        self.assertEqual(path.boundingRect(), QRectF(0, 0, 500, 100))
        self.assertTrue(path.elementAt(2).isCurveTo())
        for i, y in enumerate((100, 0, 0, 100, 75)):
            self.assertEqual(path.elementAt(1 + 3 * i).y, y)

    def test_section_edit(self):
        b = Board()
        original = b.dimensions()
        self.assertAlmostEqual(original.litres, 35.816282, places=5)
        p = b.slices[2].points["Deck 1"].p
        b.change((SECTION, "Deck 1", 2), "anchor", p - 4j)
        d = b.dimensions()
        self.assertLess(d.volume, original.volume)
        self.assertEqual(sum(d.volume_bins), d.volume)
        self.assertEqual(d.volume_bins[0], original.volume_bins[0])

    def test_open_chart_tracks_history(self):
        app = QApplication.instance() or QApplication([])
        e = Editor(initial_board=Board())
        self.addCleanup(e.close)
        e.show()
        v = e.volume
        v.click()
        app.processEvents()
        self.assertTrue(v.dialog.isVisible())
        initial = v.chart.bars
        self.assertEqual(len(initial), 240)
        self.assertAlmostEqual(sum(v.chart.quarters), sum(initial))
        self.assertIn("35.82 L", v.text())
        e.editing.move_control_point((TOP, APEX, 1), "anchor", 975 + 280j)
        QTest.qWait(250)
        edited = v.chart.bars
        self.assertGreater(sum(edited), sum(initial))
        self.assertIn(f"{sum(edited):.2f} L", v.text())
        for redo, expected in [(False, initial), (True, edited)]:
            e.travel(redo)
            QTest.qWait(250)
            self.assertEqual(v.chart.bars, expected)
            for q, volume in enumerate(v.chart.quarters):
                self.assertAlmostEqual(volume, sum(expected[q * 60 : q * 60 + 60]))
