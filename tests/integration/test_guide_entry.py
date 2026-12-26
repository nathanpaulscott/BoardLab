"""Real table gestures, ruler decisions and export notifications."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox

from boardlab.model.bezier import value
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from boardlab.model.guides import LOWER, UPPER
from boardlab.model.measurements import stringer
from boardlab.units import Units
from boardlab.views.guide_layer import SHARED_COLOR, guide_color
from boardlab.views.main_window import Editor


class GuideEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor()
        self.addCleanup(self.e.close)
        self.e.show()
        self.e.guide_tools.open()
        self.d = self.e.guide_tools.dialog
        self.t = self.d.table
        self.g = self.d.guides
        self.app.processEvents()

    def editor(self):
        self.app.processEvents()
        w = self.app.focusWidget()
        self.assertIsInstance(w, QLineEdit)
        return w

    def click(self, row, col):
        pos = self.t.visualItemRect(self.t.item(row, col)).center()
        QTest.mouseClick(self.t.viewport(), Qt.LeftButton, pos=pos)
        self.app.processEvents()

    def test_exact_min_max_in_fractional_stringer_units(self):
        self.e.prefs.units = Units(3, 8)
        self.d.along.click()
        b = self.e.board
        self.click(0, 0)
        QTest.keyClicks(self.editor(), "mAx")
        QTest.keyClick(self.editor(), Qt.Key_Tab)
        self.assertEqual(self.t.item(0, 0).text(), self.d.units.show(stringer(b).length, True))
        self.assertEqual(self.t.currentColumn(), 1)
        QTest.keyClick(self.editor(), Qt.Key_Tab)
        self.assertEqual(self.g.points(SIDE), (b.curve(BASE, SIDE)[-1].p,))
        QTest.keyClicks(self.editor(), "Min")
        QTest.keyClick(self.editor(), Qt.Key_Return)
        QTest.keyClick(self.editor(), Qt.Key_Return)
        self.assertEqual(self.g.points(SIDE)[1], b.curve(BASE, SIDE)[0].p)
        self.assertTrue(self.t.item(1, 1).flags() & Qt.ItemIsEditable)
        self.assertEqual((self.t.currentRow(), self.t.currentColumn()), (2, 0))
        self.assertEqual(len(self.g.past), 2)

    def test_click_accepts_working_curve_and_preserves_existing_measurements(self):
        self.d.choose_key(TOP)
        self.t.replace_text(f"300,99\n150,41\n0,17\n{self.e.board.length},4")
        self.t.sortItems(0, Qt.AscendingOrder)
        f = self.e.app.fitting
        rev, copy = f.start(self.d.fit.options())
        copy.curve(APEX, TOP)[2].p += 50j
        f.receive(rev, copy)
        self.click(4, 0)
        QTest.keyClicks(self.editor(), "222")
        self.click(4, 1)
        want = value(self.e.board.curve(APEX, TOP), 222)
        self.assertEqual(self.editor().selectedText(), self.d.units.show(want, True))
        self.click(0, 0)
        self.assertEqual(
            self.g.points(TOP),
            (300 + 99j, 150 + 41j, 17j, self.e.board.length + 4j, complex(222, want)),
        )
        self.assertIsNone(f.preview)
        self.assertEqual(self.t.item(2, 0).text(), "222")

    def test_slice_swatch_and_suggestion(self):
        for i, key in enumerate((UPPER, LOWER)):
            self.d.choose_key(key)
            self.app.processEvents()
            pix = self.d.surface.itemIcon(i).pixmap(12, 12)
            self.assertEqual(pix.toImage().pixelColor(5, 5).name(), guide_color(key))
            self.g.replace(key, ())
            self.t.append_row()
            QTest.keyClicks(self.editor(), "max")
            QTest.keyClick(self.editor(), Qt.Key_Tab)
            QTest.keyClick(self.editor(), Qt.Key_Tab)
            self.assertEqual(
                self.g.points(key), (self.e.board.slices[self.e.station].points[APEX].p,)
            )
            for col in (0, 1):
                self.assertTrue(self.t.item(0, col).flags() & Qt.ItemIsEditable)
            QTest.keyClick(self.editor(), Qt.Key_Escape)
        self.assertNotEqual(guide_color(UPPER), guide_color(LOWER))

    def test_outside_import_preview_disabled(self):
        self.t.replace_text("100,40\n2000,35")
        self.assertEqual(self.g.points(SIDE)[1], 2000 + 35j)
        self.assertFalse(self.d.fit.preview.isEnabled())
        self.assertIn("outside", self.d.fit.stats.text())

    def test_spreadsheet_paste_while_entering_row(self):
        self.t.append_row()
        self.app.clipboard().setText("100\t40\n650\t30")
        QTest.keyClick(self.editor(), Qt.Key_V, Qt.ControlModifier)
        self.assertEqual(self.g.points(SIDE), (100 + 40j, 650 + 30j))

    def choose(self, text):
        buttons = []

        def click():
            box = self.app.activeModalWidget()
            buttons.extend(b.text() for b in box.buttons())
            for b in box.buttons():
                if b.text() == text:
                    b.click()
                    return
            box.reject()

        QTimer.singleShot(0, click)
        self.d.along.click()
        self.assertIn(text, buttons)

    def test_ruler_choices_and_preview(self):
        self.t.replace_text(f"500,20\n1000,9\n0,60\n{self.e.board.length},111")
        original = self.g.points(SIDE)
        f = self.e.app.fitting
        rev, copy = f.start(self.d.fit.options())
        f.receive(rev, copy)
        self.choose("Cancel")
        self.assertFalse(self.d.along.isChecked())
        self.assertIs(f.preview, copy)
        self.choose("Keep X values")
        self.assertIsNone(f.preview)
        self.assertEqual(self.t.item(1, 0).text(), "1000")
        self.assertLess(self.g.points(SIDE)[1].real, 1000)
        self.d.undo.click()
        self.assertFalse(self.d.along.isChecked())
        self.assertEqual(self.g.points(SIDE), original)
        self.d.redo.click()
        self.assertTrue(self.d.along.isChecked())
        self.d.choose_key(TOP)
        self.assertFalse(self.d.along.isChecked())
        self.d.choose_key(SIDE)
        moved = self.g.points(SIDE)
        self.choose("Recalculate X values")
        self.assertEqual(self.g.points(SIDE), moved)
        self.assertLess(float(self.t.item(1, 0).text()), 1000)

    def test_csv_confirmed_and_locked_file_warning(self):
        self.t.replace_text("100,20")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "guides.csv"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                self.t.csv(True)
                saved = path.read_text()
                self.assertTrue(self.t.notice.isActive())
                self.assertIn(path.name, self.d.status.text())
                self.t.replace_text("200,12")
                with (
                    patch(
                        "boardlab.views.dialogs.guide_table.write_file",
                        side_effect=PermissionError("Access denied"),
                    ),
                    patch.object(QMessageBox, "warning") as warn,
                ):
                    self.t.csv(True)
                warn.assert_called_once()
                self.assertEqual(warn.call_args.args[1], "CSV export failed")
                self.assertIn(path.name, warn.call_args.args[2])
                self.assertEqual(warn.call_args.args[3], QMessageBox.Ok)
                self.assertEqual(path.read_text(), saved)
                self.assertFalse(self.t.notice.isActive())

    def test_normalised_controls(self):
        f = self.d.fit
        self.assertEqual(
            (f.weight.minimum(), f.weight.maximum(), f.weight.singleStep()), (0, 1, 0.01)
        )
        self.assertEqual(
            (f.slider.value(), f.weight.value(), f.options().smoothing), (50, 0.5, 0.1)
        )
        f.slider.setValue(0)
        self.assertEqual(f.options().smoothing, 0)
        f.weight.setValue(1.0)
        self.assertEqual((f.slider.value(), f.options().smoothing), (100, 10000))

    def test_click_in_each_view_and_clamp_outside_x(self):
        for key in (TOP, SIDE):
            self.d.choose_key(key)
            c = self.e.views[key]
            pos = c.screen(500 + 30j).toPoint()
            QTest.mouseClick(c, Qt.LeftButton, pos=pos)
            self.assertEqual(self.g.points(key), (c.world(pos),))
            self.assertEqual(self.t.currentRow(), 0)
            for x in (-40, self.e.board.length + 40):
                QTest.mouseClick(c, Qt.LeftButton, pos=c.screen(x + 30j).toPoint())
            self.assertEqual([p.real for p in self.g.points(key)[1:]], [0, self.e.board.length])
            for i, x in enumerate((-40, self.e.board.length + 40), 1):
                clicked = c.world(c.screen(x + 30j).toPoint())
                self.assertEqual(self.g.points(key)[i].imag, clicked.imag)
                self.assertTrue(self.t.item(i, 1).flags() & Qt.ItemIsEditable)
            self.d.undo.click()
            self.d.undo.click()
            self.d.undo.click()
            self.assertFalse(self.g.points(key))
            self.d.redo.click()
            self.assertEqual(len(self.g.points(key)), 1)
        self.assertFalse(self.e.history.past)

    def test_side_target_switch_restores_own_canvas_table_and_fit(self):
        d, g = self.d, self.g
        d.choose_key(SIDE)
        length = self.e.board.length
        bottom = (60j, 500 + 15j, length + 111j)
        deck = (83j, length + 131j)
        g.replace(SIDE, bottom, 1)
        old_error = self.t.item(1, 2).text()
        self.assertTrue(old_error)
        fitting = self.e.app.fitting
        revision, copy = fitting.start(d.fit.options())
        fitting.receive(revision, copy)
        d.target.setCurrentText(DECK)
        self.app.processEvents()
        self.assertIsNone(fitting.preview)
        self.assertIsNone(g.selected)
        self.assertNotIn(SIDE, g.visible_sets())
        self.assertEqual(self.t.rowCount(), 1)
        self.assertEqual(self.t.item(0, 0).text(), "")
        self.assertIn("Tail, Nose", d.fit.stats.text())
        self.assertFalse(d.fit.preview.isEnabled())
        d.along.click()
        g.replace(SIDE, deck)
        self.assertTrue(d.fit.preview.isEnabled())
        self.assertEqual(g.visible_sets()[SIDE], deck)
        d.target.setCurrentText(BASE)
        self.assertFalse(d.along.isChecked())
        self.assertEqual(g.visible_sets()[SIDE], bottom)
        self.assertEqual(self.t.rowCount(), 4)
        self.assertEqual(self.t.item(1, 2).text(), old_error)
        d.target.setCurrentText(DECK)
        self.assertTrue(d.along.isChecked())
        self.assertEqual(self.t.rowCount(), 3)
        self.assertEqual(self.t.item(0, 1).text(), "83")
        g.replace(SIDE, ())
        self.assertFalse(d.fit.preview.isEnabled())
        d.target.setCurrentText(BASE)
        self.assertEqual(g.points(SIDE), bottom)

    def test_anchor_colours_follow_measurements_and_reset_on_inward_drag(self):
        for key in (TOP, SIDE, UPPER, LOWER):
            self.d.choose_key(key)
            section = key in (UPPER, LOWER)
            canvas = self.e.views[SECTION if section else key]
            self.g.replace(key, ())
            self.g.place(key, 20j)
            self.g.place(key, 2500 + 25j)
            self.t.sortItems(0, Qt.DescendingOrder)
            for row, point in enumerate(reversed(self.g.points(key))):
                if section:
                    stringer = "#74e59a" if key == UPPER else "#448cff"
                    expected = SHARED_COLOR if row == 0 else stringer
                else:
                    expected = "#448cff" if row == 0 else "#74e59a"
                for col in range(3):
                    item = self.t.item(row, col)
                    self.assertTrue(item.font().bold())
                    self.assertEqual(item.foreground().color().name(), expected)
                # Sample the pixel containing the intersection, before edge antialiasing.
                image = canvas.grab().toImage()
                centre = canvas.screen(point) * image.devicePixelRatio()
                pixel = image.pixelColor(int(centre.x()), int(centre.y()))
                self.assertEqual(pixel.name(), expected)
            self.g.begin(key, 1)
            self.g.move(90 + 20j)
            self.g.finish()
            for col in range(3):
                item = self.t.item(0, col)
                self.assertFalse(item.font().bold())
                self.assertEqual(item.foreground().style(), Qt.NoBrush)
                self.assertFalse(self.t.item(2, col).font().bold())
            self.g.replace(key, ())

    def test_one_measurement_per_longitudinal_endpoint(self):
        for key in (TOP, SIDE):
            self.d.choose_key(key)
            canvas = self.e.views[key]
            length = self.e.board.length
            for edge, outside in ((0, -40), (length, length + 40)):
                with self.subTest(view=key, edge=edge):
                    pos = canvas.screen(complex(outside, 30)).toPoint()
                    QTest.mouseClick(canvas, Qt.LeftButton, pos=pos)
                    original = self.g.points(key)
                    index = len(original) - 1
                    self.assertEqual(original[index], complex(edge, canvas.world(pos).imag))
                    history = len(self.g.past)
                    for x in (outside, edge):
                        second = canvas.screen(complex(x, 65)).toPoint()
                        QTest.mouseClick(canvas, Qt.LeftButton, pos=second)
                    self.assertEqual(self.g.points(key), original)
                    self.assertEqual(len(self.g.past), history)
                    self.assertTrue(self.g.place(key, complex(edge, 42), index))
                    self.assertTrue(self.g.place(key, 500 + 10j))
                    interior = len(self.g.points(key)) - 1
                    self.g.begin(key, interior)
                    self.g.move(complex(outside, 12))
                    self.g.finish()
                    self.assertEqual(self.g.points(key)[interior], 500 + 10j)
                    self.assertEqual(self.g.points(key)[index], complex(edge, 42))
                    self.assertTrue(self.g.place(key, 500 + 20j, index))
                    self.assertTrue(self.g.place(key, complex(outside, 12)))
                    self.assertEqual(self.g.points(key)[-1], complex(edge, 12))
                    self.g.replace(key, ())

    def test_slice_canvas_table_boundary_parity(self):
        c = self.e.views[SECTION]
        anchors = self.e.board.slices[self.e.station].points
        apex = anchors[APEX].p
        for key, name in ((UPPER, DECK), (LOWER, BASE)):
            self.d.choose_key(key)
            self.g.replace(key, ())
            start = anchors[name].p
            for p in (-10 + 31j, apex.real + 10 + 1j):
                QTest.mouseClick(c, Qt.LeftButton, pos=c.screen(p).toPoint())
            apex = complex(apex.real, c.world(c.screen(p).toPoint()).imag)
            self.assertEqual(self.g.points(key), (start, apex))
            self.assertEqual(self.g.shared(), apex)
            count = len(self.g.past)
            for text in ("-2", "min", "0", "max", "5000"):
                self.t.item(2, 0).setText(text)
                self.assertEqual(self.t.item(2, 0).text(), "")
            self.assertEqual(len(self.g.past), count)
            QTest.mouseClick(c, Qt.LeftButton, pos=c.screen(start).toPoint())
            QTest.keyClick(c, Qt.Key_Right)
            self.assertEqual(self.g.points(key), (start, apex))
            QTest.keyClick(c, Qt.Key_Delete)
            self.assertEqual(self.g.points(key), (apex,))
            self.t.item(1, 0).setText("-10")
            self.assertEqual(self.g.points(key), (apex, start))
            self.t.item(2, 0).setText("10")
            self.t.item(2, 1).setText("50")
            self.assertTrue(self.t.item(2, 1).flags() & Qt.ItemIsEditable)
            self.assertEqual(self.g.points(key)[2], 10 + 50j)
            self.g.begin(key, 2)
            self.g.move(-1 + 4j)
            self.g.finish()
            self.assertEqual(self.g.points(key)[2], 10 + 50j)

    def test_shared_measurement_switch_drag_delete_and_visibility(self):
        d, g = self.d, self.g
        c = self.e.views[SECTION]
        edge = g.endpoint(UPPER, float("inf")).real
        for active, other in ((UPPER, LOWER), (LOWER, UPPER)):
            d.choose_key(other)
            self.assertTrue(g.place(other, complex(edge + 10, 31)))
            common = complex(edge, 31)
            self.assertEqual(g.shared(), common)
            d.choose_key(active)
            count = len(g.past)
            QTest.mouseClick(c, Qt.LeftButton, pos=c.screen(complex(edge + 5, 50)).toPoint())
            self.assertEqual(len(g.past), count)
            self.assertEqual(g.points(active), (common,))
            self.assertEqual(self.t.item(0, 1).foreground().color().name(), SHARED_COLOR)
            self.t.item(0, 1).setText("29")
            self.assertEqual(g.points(other), (complex(edge, 29),))
            start = c.screen(g.shared()).toPoint()
            d.surface_show[other].click()
            pixel = c.grab().toImage().pixelColor(start)
            self.assertGreater(pixel.red(), pixel.green())
            d.surface_show[other].click()
            end = c.screen(120 + 25j).toPoint()
            QTest.mousePress(c, Qt.LeftButton, pos=start)
            QTest.mouseMove(c, end)
            QTest.mouseRelease(c, Qt.LeftButton, pos=end)
            self.assertIsNone(g.shared())
            self.assertEqual(d.key, active)
            self.assertFalse(g.points(other))
            self.assertLess(g.points(active)[0].real, edge)
            d.undo.click()
            self.assertEqual(g.shared(), complex(edge, 29))
            d.redo.click()
            self.assertIsNone(g.shared())
            self.assertTrue(g.place(active, complex(edge, 20)))
            QTest.keyClick(c, Qt.Key_Delete)
            self.assertFalse(g.points(other))
            self.assertEqual(len(g.points(active)), 1)
            g.replace(active, ())

    def test_fit_targets_and_editable_longitudinal_limits(self):
        for key, targets in ((SIDE, [BASE, DECK]), (TOP, [APEX])):
            self.e.board.set_projection_editable("Rail", key, True)
            self.d.choose_key(key)
            self.d.refresh()
            box = self.d.target
            self.assertEqual([box.itemText(i) for i in range(box.count())], targets)
            self.t.item(0, 0).setText("-12")
            self.t.item(0, 1).setText("55")
            self.assertEqual(self.g.points(key), (55j,))
            self.g.move(56j)
            self.assertEqual(self.g.points(key), (56j,))
            self.t.item(0, 0).setText("max")
            self.assertEqual(self.g.points(key), (self.e.board.length + 56j,))

    def test_drag_to_free_apex_and_undo(self):
        self.d.choose_key(LOWER)
        c = self.e.views[SECTION]
        apex = self.e.board.slices[self.e.station].points[APEX].p
        pos = c.screen(90 + 15j).toPoint()
        end = c.screen(apex + 12 + 20j).toPoint()
        QTest.mouseClick(c, Qt.LeftButton, pos=pos)
        old = self.g.points(LOWER)
        QTest.mousePress(c, Qt.LeftButton, pos=pos)
        QTest.mouseMove(c, end)
        QTest.mouseRelease(c, Qt.LeftButton, pos=end)
        offset = c.screen(old[0]) - QPointF(pos)
        common = complex(apex.real, c.world(QPointF(end) + offset).imag)
        self.assertEqual(self.g.points(LOWER), (common,))
        self.assertEqual(self.g.points(UPPER), (common,))
        self.assertTrue(self.t.item(0, 1).flags() & Qt.ItemIsEditable)
        self.d.undo.click()
        self.assertEqual(self.g.points(LOWER), old)
        self.assertFalse(self.g.points(UPPER))
        self.assertTrue(self.t.item(0, 1).flags() & Qt.ItemIsEditable)

    def test_csv_restores_inactive_sets_and_ruler_in_one_step(self):
        self.d.along.click()
        self.d.table.replace_text("100,21")
        self.d.choose_key(UPPER)
        self.d.table.item(0, 0).setText("max")
        self.d.table.item(0, 1).setText("33")
        expected = self.g.points(UPPER)
        self.d.choose_key(TOP)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "all.csv"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                self.t.csv(True)
            self.g.replace(UPPER, ())
            self.g.replace(SIDE, ())
            self.g.change_ruler(SIDE, False, keep_values=False)
            self.t.replace_text("250,12")
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                self.t.csv(False)
        self.assertEqual(self.g.points(TOP), (250 + 12j,))
        self.assertEqual(self.g.points(UPPER), expected)
        self.d.choose_key(SIDE)
        self.assertTrue(self.d.along.isChecked())
        self.assertEqual(self.t.item(0, 0).text(), "100")
        self.d.undo.click()
        self.assertFalse(self.g.points(UPPER))
        self.assertFalse(self.g.points(SIDE))
        self.assertFalse(self.d.along.isChecked())
        self.assertEqual(self.g.points(TOP), (250 + 12j,))

    def test_nearest_slice_notice(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "slice.csv"
            path.write_text(
                "View,Surface,Units,XAlongStringer,TargetCurve,X,Y,Z\nSlice,Upper,cm,,,0.1,2,3"
            )
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                self.t.csv(False)
            self.assertEqual(self.e.station, 0)
            self.assertIn("Requested Slice X = 1 mm", self.d.status.text())
            self.assertIn("Nearest slice X = 0 mm", self.d.status.text())
            self.assertTrue(self.t.notice.isActive())

    def test_drag_off_and_back_to_boundaries(self):
        for key in (UPPER, LOWER, TOP, SIDE):
            self.d.choose_key(key)
            c = self.e.views[SECTION if key in (UPPER, LOWER) else key]
            for edge in (0, float("inf")):
                anchor = self.g.endpoint(key, edge)
                self.g.replace(key, (anchor,))
                origin = c.screen(anchor).toPoint()
                inside = c.screen(95 + 31j if c.view == SECTION else 600 + 44j).toPoint()
                outside = c.screen(anchor + (-15 if edge == 0 else 15) + 20j).toPoint()
                QTest.mouseClick(c, Qt.LeftButton, pos=outside)
                self.assertEqual(self.g.points(key), (anchor,))
                for start, end in ((origin, inside), (inside, outside)):
                    QTest.mousePress(c, Qt.LeftButton, pos=start)
                    QTest.mouseMove(c, end)
                    QTest.mouseRelease(c, Qt.LeftButton, pos=end)
                    for col in (0, 1):
                        self.assertEqual(
                            bool(self.t.item(0, col).flags() & Qt.ItemIsEditable),
                            end == inside or c.view != SECTION or edge != 0,
                        )
                    if end == inside:
                        p = self.g.points(key)[0]
                        self.assertNotEqual(p.real, anchor.real)
                        self.assertNotEqual(p.imag, anchor.imag)
                expected = anchor
                if c.view != SECTION or edge != 0:
                    z = (c.world(outside) + p - c.world(inside)).imag
                    expected = complex(anchor.real, z)
                self.assertAlmostEqual(self.g.points(key)[0], expected)
                self.d.undo.click()
                self.assertEqual(self.g.points(key), (p,))
                self.d.redo.click()
                self.assertAlmostEqual(self.g.points(key)[0], expected)

    def test_key_anchors_follow_view_surface_and_undo(self):
        d, g = self.d, self.g

        def check(*missing):
            self.assertEqual(d.fit.preview.isEnabled(), not missing)
            if missing:
                self.assertEqual(
                    d.fit.stats.text(), "Missing key measurement anchors: " + ", ".join(missing)
                )

        for view in (SIDE, TOP):
            d.choose_key(view)
            g.replace(view, (10 + 20j, 30 + 40j))
            check("Tail", "Nose")
            self.assertTrue(self.t.item(0, 2).text())
            g.place(view, -5 + 11j)
            check("Nose")
            g.place(view, self.e.board.length + 10 + 22j)
            check()
            g.place(view, 20 + 11j, 2)
            check("Tail")
            d.undo.click()
            check()

        d.choose_key(UPPER)
        d.both.setChecked(True)
        check(DECK, BASE, APEX)
        g.place(UPPER, 0j)
        check(BASE, APEX)
        g.place(UPPER, 500 + 33j)
        check(BASE)
        d.both.setChecked(False)
        check()
        self.assertTrue(d.fit.stats.text().startswith("RMS"))
        d.choose_key(LOWER)
        check(BASE)
        g.place(LOWER, 0j)
        check()
        d.both.setChecked(True)
        check()
        g.begin(LOWER, 0)
        g.move(150 + 33j)
        g.finish()
        check(APEX)
        d.undo.click()
        check()

    def test_switch_slices_resets_table_selection_and_fit(self):
        self.d.choose_key(UPPER)
        self.e.set_station(1)
        self.t.replace_text("25,10\n80,31")
        self.g.place(UPPER, 0j)
        self.g.place(UPPER, 500 + 31j)
        expected = self.g.points(UPPER)
        self.t.setCurrentCell(1, 0)
        self.assertTrue(self.d.fit.preview.isEnabled())
        self.e.set_station(2)
        self.assertEqual(self.t.rowCount(), 1)
        self.assertIsNone(self.g.selected)
        self.assertFalse(self.d.fit.preview.isEnabled())
        self.t.replace_text("55,40")
        self.e.set_station(1)
        self.assertEqual(self.g.points(UPPER), expected)
        self.assertTrue(self.d.fit.preview.isEnabled())

    def test_independent_slice_visibility(self):
        d, g = self.d, self.g
        d.choose_key(UPPER)
        g.replace(UPPER, (95 + 45j, 135 + 35j))
        g.replace(LOWER, (95 + 5j, 135 + 8j))
        g.place(UPPER, 0j)
        g.place(LOWER, 0j)
        g.place(LOWER, 500 + 31j)
        d.both.setChecked(True)
        f = self.e.app.fitting
        rev, candidate = f.start(d.fit.options())
        f.receive(rev, candidate)
        upper, lower = d.surface_show[UPPER], d.surface_show[LOWER]
        self.assertFalse(d.show_points.isVisible())
        self.assertTrue(upper.isVisible() and lower.isVisible())
        self.assertTrue(upper.isChecked() and lower.isChecked())
        canvas = self.e.views[SECTION]
        before = canvas.grab().toImage()
        upper.click()
        self.assertNotEqual(before, canvas.grab().toImage())
        self.assertEqual(set(g.visible_sets()), {LOWER})
        self.assertIs(f.preview, candidate)
        self.assertTrue(d.both.isChecked())
        self.assertEqual(self.t.rowCount(), 5)
        QTest.mouseClick(canvas, Qt.LeftButton, pos=canvas.screen(95 + 45j).toPoint())
        self.assertIsNone(g.selected)
        self.assertEqual(len(g.points(UPPER)), 4)
        lower.click()
        self.assertFalse(g.visible_sets())
        self.assertIs(f.preview, candidate)
        upper.click()
        self.assertEqual(set(g.visible_sets()), {UPPER})
        d.choose_key(SIDE)
        self.assertTrue(d.show_points.isVisible())
        self.assertFalse(lower.isVisible())
        d.choose_key(LOWER)
        self.e.set_station(1)
        self.assertFalse(lower.isChecked())
        self.assertTrue(upper.isChecked())
        lower.click()
        self.assertFalse(g.hidden)
