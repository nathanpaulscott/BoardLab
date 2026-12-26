"""Guide table sorting must leave measurement identities and solver inputs intact."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from boardlab.io.s3dx import save_s3dx
from boardlab.model.bezier import value
from boardlab.model.curve_fitting import fit, residuals
from boardlab.model.entities import BASE, SIDE, TOP
from boardlab.model.guides import LOWER, UPPER
from boardlab.units import Units
from boardlab.views.main_window import Editor


class GuideSorting(unittest.TestCase):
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
        self.t = self.d.table
        self.app.processEvents()

    def click(self, column, order=Qt.AscendingOrder):
        header = self.t.horizontalHeader()
        pos = QPoint(header.sectionViewportPosition(column) + 12, header.height() // 2)
        QTest.mouseClick(header.viewport(), Qt.LeftButton, pos=pos)
        self.assertTrue(header.isSortIndicatorShown())
        self.assertEqual(header.sortIndicatorSection(), column)
        self.assertEqual(header.sortIndicatorOrder(), order)

    def rows(self):
        return [tuple(self.t.item(i, j).text() for j in range(3)) for i in range(self.t.rowCount())]

    def test_numeric_headers_and_sequential_numbers_in_each_view(self):
        for key in (SIDE, TOP, UPPER, LOWER):
            with self.subTest(key=key):
                self.d.choose_key(key)
                self.t.replace_text("100,20\n2,-5\n10,-18\n20,2\n200,20\n50,180")
                self.app.processEvents()
                before = self.rows()[:-1]
                signature = self.e.app.documents.signature()
                history = list(self.g.past)
                for col in range(3):
                    for order in (Qt.AscendingOrder, Qt.DescendingOrder):
                        self.click(col, order)
                        expected = sorted(
                            before,
                            key=lambda row: float(row[col]),
                            reverse=order == Qt.DescendingOrder,
                        )
                        self.assertEqual(self.rows(), expected + [("", "", "")])
                        for row in range(self.t.rowCount()):
                            self.assertEqual(self.t.model().headerData(row, Qt.Vertical), row + 1)
                self.assertEqual(self.e.app.documents.signature(), signature)
                self.assertEqual(self.g.past, history)

    def test_sorted_selection_edits_copy_export_delete_and_undo(self):
        self.t.replace_text("900,12\n100,30\n500,24")
        self.click(0)
        self.t.setCurrentCell(0, 0)
        self.assertEqual(self.g.selected, (SIDE, 1))
        self.t.currentItem().setText("1300")
        self.assertEqual(self.g.points(SIDE), (900 + 12j, 1300 + 30j, 500 + 24j))
        self.assertEqual(self.t.currentRow(), 2)
        canvas = self.e.views[SIDE]
        QTest.mouseClick(canvas, Qt.LeftButton, pos=canvas.screen(500 + 24j).toPoint())
        self.assertEqual(self.t.currentRow(), 0)
        self.assertEqual(self.g.selected, (SIDE, 2))
        self.t.item(2, 1).setSelected(True)
        self.click(0, Qt.DescendingOrder)
        self.assertEqual(self.t.currentRow(), 2)
        QTest.keyClick(self.t, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(self.app.clipboard().text(), "1300\t30\n500\t24\n")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "points.csv"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                self.t.csv(True)
            import csv

            rows = csv.DictReader(path.read_text().splitlines())
            self.assertEqual(
                [(float(r["X"]), float(r["Z"])) for r in rows], [(1300, 30), (900, 12), (500, 24)]
            )
        self.t.delete_rows()
        self.assertEqual(self.g.points(SIDE), (900 + 12j,))
        self.d.undo.click()
        self.assertEqual(self.g.points(SIDE), (900 + 12j, 1300 + 30j, 500 + 24j))
        self.assertEqual(self.t.item(0, 0).text(), "1300")

    def test_fractional_precision_partial_row_and_missing_errors(self):
        self.e.prefs.units = Units(3, 8)
        self.t.replace_text("1/2,5\n0.126,2\n1/4,3\n1/8,1")
        self.click(0)
        self.assertEqual(
            [r[:2] for r in self.rows()[:-1]],
            [("1/8", "1"), ("1/8", "2"), ("1/4", "3"), ("1/2", "5")],
        )
        self.t.item(4, 0).setText("1/16")
        self.click(0, Qt.DescendingOrder)
        self.assertEqual(self.rows()[-1], ("1/16", "", ""))
        self.t.item(4, 1).setText("7")
        self.assertAlmostEqual(self.g.points(SIDE)[-1], (1 / 16 + 7j) * 25.4)
        self.assertEqual(self.rows()[-1], ("", "", ""))
        self.t.replace_text("99,1\n2,3")
        self.click(2)
        self.click(2, Qt.DescendingOrder)
        self.assertEqual(self.rows(), [("99", "1", ""), ("2", "3", ""), ("", "", "")])

    def test_each_set_keeps_its_order_and_projected_x(self):
        self.d.along.click()
        self.t.replace_text("900,10\n100,20")
        original = self.g.points(SIDE)
        self.click(0)
        self.d.choose_key(TOP)
        self.t.replace_text("100,20\n900,10")
        self.click(1)
        self.d.choose_key(SIDE)
        self.assertEqual(self.rows()[0][:2], ("100", "20"))
        self.t.item(0, 1).setText("40")
        self.assertEqual(self.g.points(SIDE), (original[0], complex(original[1].real, 40)))
        self.d.choose_key(TOP)
        self.assertEqual(self.rows()[0][:2], ("900", "10"))

    def test_sort_does_not_change_fit_or_invalidate_preview(self):
        curve = self.e.board.curve(BASE, SIDE)
        points = tuple(complex(x, value(curve, x) + 0.2) for x in range(100, 1801, 100))
        points += (curve[0].p, curve[-1].p)
        self.g.replace(SIDE, points)
        options = self.d.fit.options()
        fitting = self.e.app.fitting
        revision, detached = fitting.start(options)
        candidate = fit(detached, options)
        self.click(2)
        self.assertTrue(fitting.receive(revision, candidate))
        self.d.refresh()
        rows = self.rows()[:-1]
        self.assertEqual(rows, sorted(rows, key=lambda row: float(row[2])))
        errors = residuals(candidate, options)[SIDE]
        by_x = {self.d.units.show(p.real, True): f"{error:.3f}" for p, error in zip(points, errors)}
        for x, _, error in rows:
            self.assertEqual(error, by_x[x])
        self.click(2, Qt.DescendingOrder)
        self.assertIs(fitting.preview, candidate)
        self.assertTrue(self.d.fit.apply_button.isEnabled())
        self.assertEqual(self.g.points(SIDE), points)
        self.assertEqual(save_s3dx(fit(self.e.board, options)), save_s3dx(candidate))
