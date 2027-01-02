import os
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.model.bezier import value
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from boardlab.units import Units
from boardlab.views.main_window import Editor


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor(initial_board=Board())
        self.e.show()
        self.app.processEvents()

    def tearDown(self):
        self.e.close()

    def test_pointer_readout_preserves_viewports(self):
        e = self.e
        pointer = e.pointer

        def viewports():
            return [(c.geometry(), c.scales(), c.screen(100 + 50j)) for c in e.views.values()]

        initial = viewports()
        for kind in range(4):
            units = Units(kind, 256)
            e.prefs.units = units
            for view, axes in ((TOP, "XY"), (SECTION, "YZ"), (SIDE, "XZ")):
                with self.subTest(view=view, kind=kind):
                    canvas = e.views[view]
                    pos = QPoint(22 + kind, 31)
                    z = canvas.world(pos)
                    QTest.mouseMove(canvas, pos)
                    self.app.processEvents()
                    self.assertEqual(viewports(), initial)
                    x = units.show(e.display_x(z.real, view), True)
                    y = units.show(z.imag, True)
                    expected = f"{view} {axes[0]} {x} {axes[1]} {y} {units.symbol}"
                    self.assertEqual(" ".join(pointer.text().split()), expected)
                    self.assertTrue(pointer.isVisible())
                    flags = int(pointer.alignment())
                    if pointer.wordWrap():
                        flags |= int(Qt.TextWordWrap)
                    area = pointer.contentsRect()
                    bounds = pointer.fontMetrics().boundingRect(area, flags, pointer.text())
                    self.assertTrue(area.contains(bounds), (area, bounds))

    def test_top_preserves_square(self):
        top = self.e.views[TOP]
        self.assertGreater(top.height(), self.e.views[SIDE].height())
        for width, height in [(1200, 240), (640, 480), (1000, 370)]:
            top.resize(width, height)
            top.fit()
            for zoom in (1, 2.5, 0.6):
                top.zoom = zoom
                origin = top.screen(0j)
                dx = top.screen(100).x() - origin.x()
                dy = origin.y() - top.screen(100j).y()
                self.assertGreater(dx, 0)
                self.assertAlmostEqual(dx, dy)
                self.assertAlmostEqual(top.world(top.screen(100 + 100j)), 100 + 100j)

    def drag(self, key, part, delta, cancel=False):
        v = self.e.views[key[0]]
        self.e.select(key)
        self.app.processEvents()
        p = next(p.toPoint() for k, t, p in v.hits if k == key and t == part)
        QTest.mousePress(v, Qt.LeftButton, pos=p)
        QTest.mouseMove(v, p + delta)
        if cancel:
            QTest.keyClick(v, Qt.Key_Escape)
        QTest.mouseRelease(v, Qt.LeftButton, pos=p + delta)
        self.app.processEvents()

    def test_independent_projection_visibility(self):
        e = self.e

        def box(name, col):
            return e.matrix.itemAtPosition(e.board.names.index(name) + 2, col).widget()

        for name in (DECK, BASE):
            self.assertFalse(box(name, 1).isEnabled())
            self.assertTrue(box(name, 2).isEnabled())
        box(APEX, 1).click()
        box(APEX, 2).click()
        box(APEX, 4).click()
        self.assertFalse(box(APEX, 1).isChecked())
        self.assertTrue(box(APEX, 2).isChecked())
        for col, expected in [(None, (False, True)), (1, (True, True)), (2, (True, False))]:
            if col:
                box(APEX, col).click()
            for view, shown in zip((TOP, SIDE), expected):
                canvas = e.views[view]
                canvas.grab()
                self.assertEqual(any(k[1] == APEX for k, _, _ in canvas.hits), shown)
                self.assertIn(view, e.board.longitudinal[APEX].editable)

    def test_apex_side_checkbox(self):
        e = self.e
        row = e.board.names.index(APEX) + 2
        top = e.matrix.itemAtPosition(row, 3).widget()
        side = e.matrix.itemAtPosition(row, 4).widget()
        self.assertTrue(top.isChecked())
        self.assertFalse(top.isEnabled())
        self.assertTrue(side.isEnabled())
        self.assertFalse(side.isChecked())
        e.deselect()
        side.click()
        self.app.processEvents()
        self.assertIsNone(e.part)
        self.assertTrue(any(k[1] == APEX for k, _, _ in e.views[SIDE].hits))
        e.undo.click()
        self.assertNotIn(SIDE, e.board.longitudinal[APEX].editable)
        e.redo.click()
        self.assertIn(SIDE, e.board.longitudinal[APEX].editable)
        e.select((SIDE, APEX, 2), "incoming")
        e.matrix.itemAtPosition(row, 4).widget().click()
        self.assertTrue(e.inactive_selection())

    def test_drag_undo(self):
        e = self.e
        before = deepcopy(e.board.slices)
        self.drag((TOP, APEX, 1), "anchor", QPoint(18, 10))
        self.assertNotEqual(e.board.slices, before)
        self.assertEqual(len(e.past), 1)
        e.undo.click()
        self.assertEqual(e.board.slices, before)
        e.redo.click()
        self.assertNotEqual(e.board.slices, before)
        last = deepcopy(e.board.slices)
        self.drag((SECTION, APEX, 2), "anchor", QPoint(20, 6), True)
        self.assertEqual(e.board.slices, last)

    def test_drag_passive_in_each_view(self):
        e = self.e
        for key in ((TOP, APEX, 1), (SIDE, BASE, 1), (SECTION, "Rail", 2)):
            with self.subTest(key=key):
                e.select(key)
                e.editing.set_tangent_mode("Passive")
                chain, i = e.board.chain(*key)
                before = deepcopy(chain)
                self.drag(key, "anchor", QPoint(-19, 5))
                after = deepcopy(chain)
                self.assertNotEqual(after[i].p, before[i].p)
                self.assertEqual(after[i].mode, "Passive")
                self.assertEqual(after[i - 1].outgoing, before[i - 1].outgoing)
                self.assertEqual(after[i + 1].incoming, before[i + 1].incoming)
                e.undo.click()
                self.assertEqual(e.board.chain(*key)[0], before)
                e.redo.click()
                self.assertEqual(e.board.chain(*key)[0], after)
                self.drag(key, "anchor", QPoint(12, 3), cancel=True)
                self.assertEqual(e.board.chain(*key)[0], after)

    def test_tangent_ownership_gui(self):
        e = self.e
        self.assertNotIn((APEX, TOP), e.auto_fit)
        self.assertNotIn((BASE, SIDE), e.auto_fit)
        self.assertTrue(e.auto_fit[APEX, SIDE].isChecked())
        e.toggle(APEX, SIDE, True)
        self.assertFalse(e.auto_fit[APEX, SIDE].isEnabled())
        e.toggle(APEX, SIDE, False)
        self.assertTrue(e.auto_fit[APEX, SIDE].isChecked())
        e.toggle(APEX, SIDE, True)
        e.select((SIDE, APEX, 2), "outgoing")
        QTest.keyClick(e.views[SIDE], Qt.Key_Down)
        self.assertFalse(e.auto_fit[APEX, SIDE].isChecked())
        manual = deepcopy(e.board.projection(APEX, SIDE))
        e.toggle(APEX, SIDE, False)
        self.assertEqual(e.board.curve(APEX, SIDE), manual.curve)
        self.assertTrue(e.auto_fit[APEX, SIDE].isEnabled())
        e.auto_fit[APEX, SIDE].click()
        self.assertTrue(e.board.projection(APEX, SIDE).tangent_auto)
        self.assertFalse(e.board.projection(APEX, SIDE).editable)
        e.undo.click()
        e.toggle(APEX, SIDE, True)
        self.assertEqual(e.board.projection(APEX, SIDE), manual)

    def test_freeze_curve_from_sidebar(self):
        e = self.e
        plan = deepcopy(e.board.curve("Rail", TOP))
        side = deepcopy(e.board.projection("Rail", SIDE))
        slices = deepcopy(e.board.slices)
        e.auto_fit["Rail", TOP].click()
        self.assertFalse(e.board.projection("Rail", TOP).tangent_auto)
        self.assertEqual(e.board.curve("Rail", TOP), plan)
        self.assertEqual(e.board.projection("Rail", SIDE), side)
        self.assertEqual(e.board.slices, slices)
        e.history.undo()
        self.assertTrue(e.auto_fit["Rail", TOP].isChecked())
        self.assertEqual(e.board.curve("Rail", TOP), plan)
        e.history.redo()
        self.assertFalse(e.auto_fit["Rail", TOP].isChecked())
        self.assertEqual(e.board.curve("Rail", TOP), plan)
        e.auto_fit["Rail", TOP].click()
        self.assertTrue(e.board.projection("Rail", TOP).tangent_auto)
        self.assertEqual(e.board.projection("Rail", SIDE), side)

    def test_overlapping_curves_have_independent_tangent_choices(self):
        canvas, pos = self.clustered_nose()
        menu, actions = self.open_picker(canvas, pos, Qt.RightButton)
        self.assertFalse(any(k[0] in ("auto", "manual") for k in actions))
        menu.close()
        self.e.toggle("Deck 1", TOP, False)
        self.e.auto_fit["Deck 1", TOP].click()
        self.assertFalse(self.e.board.projection("Deck 1", TOP).tangent_auto)
        self.assertTrue(self.e.board.projection("Rail", TOP).tangent_auto)

    def test_startup_slice_two_numeric_height(self):
        e = Editor()
        self.addCleanup(e.close)
        e.select((SECTION, "Deck 1", 1), "anchor")
        section = e.board.slices[1]
        e.editing.move_control_point(e.key, "anchor", section.points["Deck 1"].p + 0.5j)
        e.select((SECTION, APEX, 1), "anchor")
        old = section.points[APEX].p
        plan = deepcopy(e.board.curve(APEX, TOP))
        height = e.fields["anchor", 1]
        self.assertTrue(height.isEnabled())
        height.setText("66.25")
        height.setModified(True)
        height.editingFinished.emit()
        self.assertEqual(section.points[APEX].p, complex(old.real, 66.25))
        self.assertAlmostEqual(value(e.board.curve(APEX, SIDE), section.x), 66.25)
        self.assertEqual(e.board.curve(APEX, TOP), plan)
        e.undo.click()
        self.assertEqual(e.board.slices[1].points[APEX].p, old)

    def test_slice_apex_height_drag(self):
        e = self.e
        key = (SECTION, APEX, 2)
        before = deepcopy(e.board.slices[2].points[APEX])
        self.drag(key, "anchor", QPoint(9, 6))
        after = e.board.slices[2].points[APEX]
        self.assertFalse(e.fields["anchor", 0].isEnabled())
        self.assertTrue(e.fields["anchor", 1].isEnabled())
        self.assertEqual(after.p.real, before.p.real)
        self.assertNotEqual(after.p.imag, before.p.imag)
        self.assertEqual(after.incoming, before.incoming)
        self.assertEqual(after.outgoing, before.outgoing)
        self.assertAlmostEqual(value(e.board.curve(APEX, SIDE), e.board.slices[2].x), after.p.imag)
        e.undo.click()
        self.assertEqual(e.board.slices[2].points[APEX], before)
        e.redo.click()
        self.assertEqual(e.board.slices[2].points[APEX], after)
        e.toggle(APEX, SIDE, True)
        self.assertFalse(e.fields["anchor", 1].isEnabled())

    def test_reselect_manual_apex_by_x(self):
        e = self.e
        e.toggle(APEX, SIDE, True)
        e.remove_anchor((SIDE, APEX, 1))
        e.select((SIDE, APEX, 2), "outgoing")
        e.editing.move_control_point(e.key, "outgoing", 1600 + 39j)
        old = deepcopy(e.board.curve(APEX, SIDE)[2])
        for enabled in (False, True, False):
            e.toggle(APEX, SIDE, enabled)
            pts, i = e.selected_geometry()
            self.assertEqual(pts[i].p, old.p)
            self.assertEqual(pts[i].outgoing, old.outgoing)
            self.assertFalse(e.board.projection(APEX, SIDE).tangent_auto)

    def test_nose_tangent_toggle(self):
        e = self.e
        e.set_station(4)

        def toggle():
            e.matrix.itemAtPosition(5, 3).widget().click()

        toggle()
        self.drag((TOP, "Rail", 4), "incoming", QPoint(-25, 12))
        tangent = e.board.curve("Rail", TOP)[-1].incoming
        toggle()
        self.assertEqual(e.board.curve("Rail", TOP)[-1].incoming, tangent)
        e.undo.click()
        e.redo.click()
        toggle()
        self.assertEqual(e.board.curve("Rail", TOP)[-1].incoming, tangent)
        e.select((TOP, "Rail", 2))
        e.remove_anchor()
        toggle()
        toggle()
        self.assertIsNone(e.part)
        self.assertEqual(len(e.board.curve("Rail", TOP)), 4)

    def clustered_nose(self):
        e = self.e
        e.set_station(4)
        for n in ("Deck 1", "Rail"):
            e.toggle(n, TOP, True)
        self.app.processEvents()
        c = e.views[TOP]
        return c, c.screen(e.board.curve("Rail", TOP)[-1].p).toPoint()

    def open_picker(self, c, pos, button=Qt.LeftButton):
        QTest.mouseClick(c, button, pos=pos)
        self.app.processEvents()
        menu = self.app.activePopupWidget()
        self.assertIsNotNone(menu)
        return menu, {a.data(): a for a in menu.actions() if a.data()}

    def choose_action(self, menu, action):
        QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(action).center())
        self.app.processEvents()
        self.assertIsNone(self.app.activePopupWidget())

    def test_pick_and_nudge_each_nose(self):
        e = self.e
        c, pos = self.clustered_nose()
        keys = [(TOP, n, len(e.board.curve(n, TOP)) - 1) for n in ("Deck 1", APEX, "Rail")]
        for key in keys:
            menu, items = self.open_picker(c, pos)
            self.assertEqual(set(items), {(k, "anchor") for k in keys})
            self.choose_action(menu, items[key, "anchor"])
            self.assertEqual((e.key, e.part), (key, "anchor"))
            self.assertTrue(c.hasFocus())
            before = {k: e.board.curve(k[1], TOP)[-1].p for k in keys}
            QTest.keyClick(c, Qt.Key_Up)
            for k in keys:
                self.assertAlmostEqual(
                    e.board.curve(k[1], TOP)[-1].p,
                    before[k] + (0.1j if k == key else 0),
                )

    def test_cancel_and_hidden(self):
        e = self.e
        c, pos = self.clustered_nose()
        e.visibility("Deck 1", c.view, False)
        self.app.processEvents()
        before = e.history.snapshot()
        menu, items = self.open_picker(c, pos)
        self.assertEqual({key[1] for key, part in items}, {"Rail", APEX})
        QTest.keyClick(menu, Qt.Key_Escape)
        self.app.processEvents()
        self.assertIsNone(self.app.activePopupWidget())
        self.assertEqual((e.key, e.station, e.part), (before.key, before.station, before.part))
        self.assertEqual(e.board.longitudinal, before[0].longitudinal)
        self.assertEqual(e.board.slices, before[0].slices)

    def test_pick_drag_and_numeric(self):
        e = self.e
        c, pos = self.clustered_nose()
        menu, items = self.open_picker(c, pos)
        key = (TOP, "Deck 1", 4)
        self.choose_action(menu, items[key, "anchor"])
        before = e.board.curve("Deck 1", TOP)[-1].p
        rail = e.board.curve("Rail", TOP)[-1].p
        QTest.mousePress(c, Qt.LeftButton, pos=pos)
        QTest.mouseMove(c, pos - QPoint(0, 5))
        QTest.mouseRelease(c, Qt.LeftButton, pos=pos - QPoint(0, 5))
        self.app.processEvents()
        self.assertGreater(e.board.curve("Deck 1", TOP)[-1].p.imag, before.imag)
        self.assertEqual(e.board.curve("Rail", TOP)[-1].p, rail)
        menu, items = self.open_picker(c, pos, Qt.RightButton)
        self.choose_action(menu, items[(TOP, APEX, 2), "anchor"])
        self.assertTrue(e.fields["anchor", 1].hasFocus())

    def test_overlapping_handle(self):
        e = self.e
        # These assertions check projected X increments.
        e.prefs.along_stringer = False
        e.update_units()
        e.refresh()
        c, pos = self.clustered_nose()
        key = (TOP, "Rail", 4)
        e.select(key)
        e.board.change(key, "incoming", e.board.curve("Rail", TOP)[-1].p - 1 + 1j)
        e.refresh()
        self.app.processEvents()
        menu, items = self.open_picker(c, pos)
        self.choose_action(menu, items[key, "incoming"])
        self.assertEqual(e.part, "incoming")
        a = e.board.curve("Rail", TOP)[-1]
        old = deepcopy(a)
        QTest.keyClick(c, Qt.Key_Left)
        self.assertEqual(a.p, old.p)
        self.assertAlmostEqual(a.incoming, old.incoming - 0.1)

    def test_scan_interaction(self):
        e = self.e
        e.overlay.click()
        e.set_station(1)
        c = e.views[TOP]
        s = e.views[SECTION]
        e.select((SECTION, "Deck 1", 1), "incoming")
        s.zoom = 1.45
        view = s.center, s.span, s.zoom
        old = e.history.snapshot()
        history = len(e.past)
        self.app.processEvents()
        QTest.mouseClick(c, Qt.LeftButton, Qt.ShiftModifier, pos=c.screen(520).toPoint())
        self.app.processEvents()
        self.assertIsNotNone(e.preview)
        self.assertFalse(s.hits)
        self.assertTrue(e.scan_exit.isVisible())
        for x in (-30, 700, 1240, 1980):
            pos = c.screen(x).toPoint()
            QTest.mouseMove(c, pos)
            self.app.processEvents()
            self.assertAlmostEqual(e.preview.x, min(e.board.length, max(0, c.world(pos).real)))
            self.assertEqual(e.preview, e.board.section_at(e.preview.x))
            self.assertFalse(s.hits)
        QTest.keyClick(c, Qt.Key_Up)
        QTest.keyClick(c, Qt.Key_Escape)
        self.app.processEvents()
        self.assertIsNone(e.preview)
        self.assertEqual((s.center, s.span, s.zoom), view)
        self.assertEqual((e.key, e.station, e.part), (old.key, old.station, old.part))
        self.assertTrue(e.overlay.isChecked())
        self.assertTrue(s.hits)
        self.assertEqual(e.board.slices, old[0].slices)
        self.assertEqual(e.board.longitudinal, old[0].longitudinal)
        self.assertEqual(len(e.past), history)

    def test_scan_over_crowded_nose(self):
        c, pos = self.clustered_nose()
        e = self.e
        before = e.history.snapshot()
        QTest.mousePress(c, Qt.LeftButton, Qt.ShiftModifier, pos=pos)
        QTest.mouseMove(c, c.screen(475).toPoint())
        QTest.mouseRelease(c, Qt.LeftButton, pos=c.screen(475).toPoint())
        self.assertIsNotNone(e.preview)
        self.assertIsNone(self.app.activePopupWidget())
        self.assertLess(abs(e.preview.x - 475), 2)
        QTest.mouseClick(c, Qt.LeftButton, pos=pos)
        self.assertIsNone(e.preview)
        self.assertEqual(e.board.slices, before[0].slices)
        self.assertEqual(e.board.longitudinal, before[0].longitudinal)

    def test_right_click_guides(self):
        e = self.e
        for v in (TOP, SIDE):
            e.toggle("Deck 1", v, True)
            c = e.views[v]
            self.app.processEvents()
            x = 799
            h = value(e.board.curve("Deck 1", v), x)
            pos = c.screen(complex(x, -h if v == TOP else h)).toPoint()
            menu, items = self.open_picker(c, pos, Qt.RightButton)
            guides = [k for k in items if k[0] == "guide"]
            self.assertEqual(guides[0][1], "Deck 1")
            self.assertNotIn("Rail", [key[1] for key in guides])
            self.choose_action(menu, items[guides[0]])
            self.assertEqual(len(e.board.slices), 5)
            self.assertEqual(e.key[:2], (v, "Deck 1"))
            self.assertAlmostEqual(e.board.curve("Deck 1", v)[e.key[2]].p.real, c.world(pos).real)
            menu, items = self.open_picker(c, pos, Qt.RightButton)
            self.assertNotIn(guides[0], items)
            self.assertTrue(any(k[0] == "slice" for k in items))
            menu.close()
            e.undo.click()
            self.assertEqual(len(e.board.curve("Deck 1", v)), 5)

    def test_right_click_new_slice(self):
        e = self.e
        e.absolute.click()
        e.overlay.click()
        for v in (TOP, SIDE):
            c = e.views[v]
            pos = c.screen(1810).toPoint()
            menu, items = self.open_picker(c, pos, Qt.RightButton)
            key = next(k for k in items if k[0] == "slice")
            self.choose_action(menu, items[key])
            self.assertEqual(e.station, 4)
            self.assertEqual(e.stations.count(), 6)
            self.assertEqual(e.board.slices[4].x, key[1])
            menu, items = self.open_picker(c, pos, Qt.RightButton)
            self.assertFalse(any(k[0] == "slice" for k in items))
            menu.close()
            e.set_station(5)
            e.undo.click()
            self.assertEqual(e.stations.count(), 5)
            e.redo.click()
            self.assertEqual(e.stations.count(), 6)
            self.assertEqual(e.station, 5)
            e.undo.click()

    def test_right_click_section(self):

        e = self.e
        c = e.views[SECTION]
        pos = c.screen(-120 + 6j).toPoint()
        menu, items = self.open_picker(c, pos, Qt.RightButton)
        self.assertTrue(all(k[0] in ("family", "remove_slice") for k in items))
        first = next(iter(items))
        self.assertIn("Bottom", items[first].text())
        with patch(
            "boardlab.views.main_window.QInputDialog.getText", return_value=("Channel", True)
        ):
            self.choose_action(menu, items[first])
        self.assertEqual(e.key, (SECTION, "Channel", 2))
        self.assertAlmostEqual(e.board.slices[2].points["Channel"].p.real, abs(c.world(pos).real))
        self.assertTrue(all("Channel" in s.points for s in e.board.slices))
        e.undo.click()
        self.assertNotIn("Channel", e.board.names)

    def test_click_away(self):
        e = self.e
        for key in [(TOP, APEX, 1), (SECTION, "Deck 1", 2), (SIDE, BASE, 1)]:
            c = e.views[key[0]]
            e.select(key, "incoming")
            self.app.processEvents()
            old = e.history.snapshot()
            QTest.mouseClick(c, Qt.LeftButton, pos=QPoint(100, 38))
            self.app.processEvents()
            self.assertIsNone(e.part)
            self.assertEqual(e.selector.currentIndex(), -1)
            self.assertFalse(any(f.isEnabled() for f in e.fields.values()))
            self.assertTrue(all(t == "anchor" for _, t, _ in c.hits))
            QTest.keyClick(c, Qt.Key_Up)
            self.assertEqual(old[0].slices, e.board.slices)
            self.assertEqual(old[0].longitudinal, e.board.longitudinal)
            self.assertEqual(e.station, old[2])
            self.assertFalse(e.past)
        e.add_slice_at(1250)
        e.undo.click()
        self.assertIsNone(e.part)
        e.redo.click()
        self.assertEqual(e.part, "anchor")

    def test_locked_markers_follow_knots_not_stations(self):

        from PySide6.QtGui import QPainter

        from boardlab.views import rendering as canvas

        e = self.e
        e.hidden = {(v, n) for v in (TOP, SIDE) for n in e.board.names if n != "Rail"}
        e.deselect()
        marks = []

        class Painter(QPainter):
            def drawEllipse(self, *args):
                if self.brush().color().name() == canvas.LOCKED_GREY.lower():
                    marks.append(args[0])
                return super().drawEllipse(*args)

        for v in (TOP, SIDE):
            c = e.views[v]
            e.toggle("Rail", v, True)
            pts = e.board.curve("Rail", v)
            # Move the central knot off the slice without adding another knot.
            e.board.change((v, "Rail", 2), "anchor", 944 + pts[2].p.imag * 1j)
            pts[
                2
            ].preserveOnSliceDeletion = False  # marker visibility is independent of deletion policy
            e.toggle("Rail", v, False)
            marks.clear()
            with patch.object(canvas, "QPainter", Painter):
                c.grab()
            self.assertEqual(marks, [c.screen(pt.p) for pt in pts])
            self.assertFalse(c.hits)
            e.toggle("Rail", v, True)
            c.grab()
            self.assertEqual([p for _, part, p in c.hits if part == "anchor"], marks)

    def test_locked_anchor_markers(self):
        e = self.e
        e.toggle("Deck 1", TOP, True)
        e.add_guide_at(TOP, "Deck 1", 760)
        e.toggle("Deck 1", TOP, False)
        for view, x in ((TOP, 760), (SIDE, 975)):
            c = e.views[view]
            a = next(a for a in e.board.curve("Deck 1", view) if a.p.real == x)
            pos = c.screen(a.p).toPoint()
            image = c.grab().toImage()
            self.assertFalse(any(k[1] == "Deck 1" for k, t, p in c.hits))
            e.visibility("Deck 1", c.view, False)
            hidden = c.grab().toImage()
            self.assertEqual(image.pixelColor(pos).name(), "#929292")
            self.assertNotEqual(image.pixelColor(pos), hidden.pixelColor(pos))
            # A round marker leaves the former square's corners clear.
            for i in (-3, 3):
                for j in (-3, 3):
                    corner = pos + QPoint(i, j)
                    self.assertNotEqual(image.pixelColor(corner).name(), "#929292")
            e.visibility("Deck 1", c.view, True)
            e.toggle("Deck 1", view, True)
            c.grab()
            self.assertTrue(any(k[1] == "Deck 1" for k, t, p in c.hits))
            e.toggle("Deck 1", view, False)

    def test_comparison_drag(self):
        e = self.e
        c = e.views[SECTION]
        e.select((SECTION, "Deck 1", 2))
        self.app.processEvents()
        pos = next(p.toPoint() for k, t, p in c.hits if k == e.key and t == "outgoing")
        initial = deepcopy(e.board.slices)
        QTest.mousePress(c, Qt.LeftButton, pos=pos)
        for d in (QPoint(10, 7), QPoint(27, 12)):
            QTest.mouseMove(c, pos + d)
            point = e.board.slices[2].points["Deck 1"]
            self.assertAlmostEqual(abs(point.incoming), abs(initial[2].points["Deck 1"].incoming))
            self.assertAlmostEqual((point.incoming / point.outgoing).imag, 0)
            self.assertEqual(e.before.slices, initial)
        QTest.mouseRelease(c, Qt.LeftButton, pos=pos + d)
        self.assertEqual(e.before.slices, initial)
        image = c.grab().toImage()
        hits = list(c.hits)
        e.prefs.show_saved_outline = False
        self.assertNotEqual(c.grab().toImage(), image)
        self.assertEqual(c.hits, hits)
        e.prefs.show_saved_outline = True
        self.assertEqual(c.grab().toImage(), image)
        e.undo.click()
        self.assertEqual(e.board.slices, initial)
        self.assertEqual(e.before.slices, initial)
        self.drag((SECTION, "Deck 1", 2), "outgoing", QPoint(27, 12), True)
        self.assertEqual(e.before.slices, initial)
        self.assertEqual(e.board.slices, initial)

    def test_comparison_nudge(self):
        e = self.e
        c = self.click_part((SECTION, "Deck 1", 2), "outgoing")
        p = e.board.slices[2].points["Deck 1"]
        old = deepcopy(p)
        QTest.keyClick(c, Qt.Key_Right, Qt.ShiftModifier)
        self.assertEqual(e.before.slices[2].points["Deck 1"], old)
        self.assertAlmostEqual(abs(p.incoming), abs(old.incoming))
        self.assertAlmostEqual(p.outgoing, old.outgoing + 1)
        e.select(e.key, "outgoing")
        self.assertEqual(e.before.slices[2].points["Deck 1"], old)
        QTest.keyClick(c, Qt.Key_Right)
        self.drag((SECTION, "Deck 1", 2), "outgoing", QPoint(12, 6))
        self.assertEqual(e.before.slices[2].points["Deck 1"], old)
        e.select((SECTION, APEX, 2))
        field = e.fields["anchor", 1]
        field.setText("30")
        field.setModified(True)
        field.editingFinished.emit()
        self.assertEqual(e.board.slices[2].points[APEX].p.imag, 30)
        QTest.keyClick(c, Qt.Key_Escape)
        e.scan(500)
        comparison = c.grab().toImage()
        e.prefs.show_saved_outline = False
        self.assertNotEqual(c.grab().toImage(), comparison)
        e.prefs.show_saved_outline = True
        self.assertFalse(c.hits)
        e.stop_scan()
        self.assertEqual(e.before.slices[2].points["Deck 1"], old)
        self.assertNotEqual(e.before.slices[2].points[APEX].p.imag, 30)

    def test_paste_comparison_persists(self):
        e = self.e
        c = e.views[SECTION]
        baseline = deepcopy(e.board.slices)
        e.board.change((SECTION, "Rail", 2), "anchor", 190 + 12j)
        e.copy_profile()
        e.set_station(1)
        original = deepcopy(e.board.slices)
        QTest.keyClick(c, Qt.Key_V, Qt.ControlModifier)
        self.assertNotEqual(e.board.slices, original)
        image = c.grab().toImage()
        QTest.qWait(1750)
        self.assertEqual(e.before.slices, baseline)
        self.assertEqual(c.grab().toImage(), image)
        QTest.mouseClick(c, Qt.LeftButton, pos=QPoint(20, 35))
        self.assertEqual(e.before.slices, baseline)
        e.set_station(3)
        self.assertEqual(e.before.slices, baseline)
        e.set_station(1)
        self.assertEqual(e.before.slices, baseline)

    def test_outline_survives_switching_views(self):
        e = self.e
        first = deepcopy(e.board.longitudinal)
        for view, name in ((TOP, APEX), (SIDE, DECK)):
            c = e.views[view]
            e.select((view, name, 1), "outgoing")
            for _ in range(2):
                old = deepcopy(e.board.curve(name, view))
                QTest.keyClick(c, Qt.Key_Right, Qt.ShiftModifier)
                self.assertNotEqual(e.board.curve(name, view), old)
                e.select(e.key, "outgoing")
                self.assertEqual(e.before.longitudinal, first)
            QTest.mouseClick(e.views[SECTION], Qt.LeftButton, pos=QPoint(20, 35))
            self.assertEqual(e.before.longitudinal, first)

    def test_open_warns_once_without_merging_close_slices(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        board = Board()
        board.insert_slice(board.slices[1].x + 0.01985)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "close.s3dx"
            path.write_bytes(save_s3dx(board))
            for standard_only in (False, True):
                with (
                    patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
                    patch.object(QMessageBox, "warning") as popup,
                ):
                    self.e.files.open(standard_only)
                popup.assert_called_once()
                message = popup.call_args.args[2]
                self.assertIn("Slices 2 and 3 are 0.01985 mm apart", message)
                self.assertEqual(message.count("apart"), 1)
                expected, _, _ = load_s3dx(path.read_bytes(), standard_only=standard_only)
                self.assertEqual([s.x for s in self.e.board.slices], [s.x for s in expected.slices])
                self.assertFalse(self.e.app.documents.dirty)

    def test_reopen_same_file_after_save_prompt(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        e = self.e
        with TemporaryDirectory() as folder:
            path = Path(folder) / "board.s3dx"
            with patch.object(e.files, "destination", return_value=path):
                self.assertTrue(e.files.save())
            e.editing.scale_board(1.1)
            length = e.board.length
            with (
                patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
                patch.object(QMessageBox, "question", return_value=QMessageBox.Save) as prompt,
            ):
                e.files.open()
            prompt.assert_called_once()
            self.assertEqual(load_s3dx(path.read_bytes())[0].length, length)
            self.assertEqual(e.board.length, length)
            self.assertEqual(e.before.length, length)
            self.assertFalse(e.app.documents.dirty)

    def test_reset_undo_redo_restores_save_target_and_title(self):
        e = self.e
        with TemporaryDirectory() as folder:
            a = Path(folder) / "A.s3dx"
            b = Path(folder) / "B.s3dx"
            with patch.object(e.files, "destination", side_effect=[a, b]):
                self.assertTrue(e.files.save())
                e.editing.scale_board(1.1)
                length = e.board.length
                e.reset()
                self.assertTrue(e.files.save())
            saved_b = b.read_bytes()
            e.undo.click()
            self.assertEqual(e.files.path, a)
            self.assertIn(a.name, e.windowTitle())
            self.assertTrue(e.app.documents.dirty)
            QTest.keyClick(e.views[SECTION], Qt.Key_S, Qt.ControlModifier)
            self.assertEqual(load_s3dx(a.read_bytes())[0].length, length)
            self.assertEqual(b.read_bytes(), saved_b)
            e.redo.click()
            self.assertEqual(e.files.path, b)
            self.assertIn(b.name, e.windowTitle())
            self.assertFalse(e.app.documents.dirty)

    def test_saved_outline_refreshes_in_all_views(self):
        e = self.e
        self.assertTrue(e.prefs.show_saved_outline)
        e.editing.move_control_point((SECTION, "Deck 1", 2), "anchor", 170 + 32j)

        def images():
            return {v: c.grab().toImage() for v, c in e.views.items()}

        before = images()
        cameras = [(c.center, c.zoom) for c in e.views.values()]
        with patch.object(e.files, "destination", return_value=None):
            self.assertFalse(e.files.save(True))
        self.assertEqual(images(), before)
        e.prefs.show_saved_outline = False
        hidden = images()
        for view in (TOP, SIDE, SECTION):
            self.assertNotEqual(before[view], hidden[view], view)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.s3dx"
            with patch.object(e.files, "destination", return_value=path):
                self.assertTrue(e.files.save(True))
            e.prefs.show_saved_outline = True
            self.assertEqual(images(), hidden)
            self.assertEqual([(c.center, c.zoom) for c in e.views.values()], cameras)
            saved = deepcopy(e.board.slices)
            e.history.undo()
            self.assertNotEqual(e.board.slices, saved)
            self.assertEqual(e.before.slices, saved)
            e.history.redo()
            self.assertEqual(images(), hidden)
            e.editing.nudge(1j, 1)
            self.assertNotEqual(e.board.slices, saved)
            self.assertTrue(e.files.save())
            self.assertEqual(e.before.slices, e.board.slices)

    def test_saved_outline_after_topology_changes(self):
        e = self.e
        e.editing.add_slice_at(610)
        with patch.object(e.before, "section_at", wraps=e.before.section_at) as sample:
            e.views[SECTION].grab()
            sample.assert_called_with(610)
        e.editing.insert_curve("Rail", "Channel", 0.5)
        for canvas in e.views.values():
            canvas.grab()
        with TemporaryDirectory() as folder:
            e.app.documents.save_as(Path(folder) / "channel.s3dx")
        e.editing.remove_anchor((SECTION, "Channel", e.station))
        self.assertIn("Channel", e.before.names)
        self.assertNotIn("Channel", e.board.names)
        for canvas in e.views.values():
            canvas.grab()
            self.assertFalse(any(key[1] == "Channel" for key, _, _ in canvas.hits))
        e.editing.scale_board(1.1)
        e.set_station(len(e.board.slices) - 1)
        with patch.object(e.before, "section_at", wraps=e.before.section_at) as sample:
            e.views[SECTION].grab()
            sample.assert_not_called()

    def test_toggle_keeps_selection(self):
        e = self.e
        e.deselect()
        e.toggle("Rail", TOP, True)
        self.assertIsNone(e.part)
        e.toggle("Rail", TOP, False)
        self.assertIsNone(e.part)
        e.select((SECTION, "Deck 1", 2), "outgoing")
        e.toggle("Deck 1", TOP, True)
        self.assertEqual((e.key, e.part), ((SECTION, "Deck 1", 2), "outgoing"))
        self.assertFalse(e.fields["anchor", 0].isEnabled())
        e.select((TOP, "Deck 1", 3), "incoming")
        e.toggle("Deck 1", TOP, False)
        self.assertEqual((e.key, e.part), ((TOP, "Deck 1", 3), "incoming"))
        self.assertFalse(any(w.isEnabled() for w in e.fields.values()))
        self.assertFalse(e.delete.isEnabled())
        before = deepcopy(e.board.longitudinal)
        QTest.keyClick(e.views[TOP], Qt.Key_Up)
        self.assertEqual(e.board.longitudinal, before)
        e.toggle("Deck 1", TOP, True)
        self.assertTrue(e.fields["incoming", 0].isEnabled())
        self.assertEqual((e.key, e.part), ((TOP, "Deck 1", 3), "incoming"))

    def test_remove_popup(self):
        e = self.e
        for n, v in ((APEX, TOP), (BASE, SIDE)):
            c = e.views[v]
            e.add_guide_at(v, n, 710)
            self.app.processEvents()
            pos = c.screen(e.board.curve(n, v)[1].p).toPoint()
            menu, actions = self.open_picker(c, pos, Qt.RightButton)
            self.choose_action(menu, actions["remove", (v, n, 1)])
            self.assertEqual(len(e.board.curve(n, v)), 3)
            self.assertIsNone(e.part)
            e.select((v, n, 1))
            self.assertFalse(e.delete.isEnabled())
            self.app.processEvents()
            menu, actions = self.open_picker(
                c, c.screen(e.board.curve(n, v)[1].p).toPoint(), Qt.RightButton
            )
            self.assertFalse(any(k[0] == "remove" for k in actions))
            menu.close()
            e.undo.click()
            self.assertEqual(len(e.board.curve(n, v)), 4)
            e.redo.click()
            self.assertEqual(len(e.board.curve(n, v)), 3)

    def test_remove_added_family(self):

        from PySide6.QtWidgets import QMessageBox

        e = self.e
        e.board.insert_longitudinal_curve(DECK, "New deck")
        e.rebuild()
        self.app.processEvents()
        c = e.views[SECTION]
        pos = c.screen(e.board.slices[2].points["New deck"].p).toPoint()
        key = (SECTION, "New deck", 2)
        menu, items = self.open_picker(c, pos, Qt.RightButton)
        with patch("boardlab.views.main_window.QMessageBox.question", return_value=QMessageBox.Yes):
            self.choose_action(menu, items["remove", key])
        self.assertEqual(len(e.board.names), 5)
        self.assertTrue(all("New deck" not in s.points for s in e.board.slices))
        e.undo.click()
        self.assertTrue(all("New deck" in s.points for s in e.board.slices))
        e.redo.click()
        self.assertEqual(len(e.board.names), 5)

    def test_coincident_handle_first_click(self):
        e = self.e
        for key in ((TOP, APEX, 1), (SECTION, "Deck 1", 2), (SIDE, DECK, 1)):
            c = e.views[key[0]]
            pts, i = e.board.chain(*key)
            a = pts[i]
            anchor = a.p
            for part in ("incoming", "outgoing"):
                e.board.change(key, part, anchor)
            e.deselect()
            self.app.processEvents()
            pos = c.screen(anchor).toPoint()
            for part, dx in (("outgoing", 9), ("incoming", -9)):
                menu, items = self.open_picker(c, pos)
                self.assertIn((key, "anchor"), items)
                self.assertIn((key, part), items)
                self.choose_action(menu, items[key, part])
                self.assertEqual((e.key, e.part), (key, part))
                self.assertTrue(e.status.text().startswith(part.title()))
                ink = c.grab().toImage().pixelColor(pos)
                if part == "outgoing":
                    self.assertGreater(ink.blue(), ink.red())
                else:
                    self.assertGreater(ink.green(), ink.red())
                QTest.mousePress(c, Qt.LeftButton, pos=pos)
                QTest.mouseMove(c, pos + QPoint(dx, 0))
                QTest.mouseRelease(c, Qt.LeftButton, pos=pos + QPoint(dx, 0))
                self.app.processEvents()
                self.assertEqual(a.p, anchor)
                self.assertAlmostEqual(getattr(a, part).real, dx / c.scales()[0], 6)
                self.assertEqual(e.part, part)

    def test_coincident_handle_keys_undo(self):
        e = self.e
        c = e.views[SECTION]
        key = (SECTION, "Deck 1", 2)
        a = e.board.slices[2].points["Deck 1"]
        anchor = a.p
        e.board.change(key, "outgoing", anchor)
        e.select(key)
        self.app.processEvents()
        pos = c.screen(anchor).toPoint()
        menu, items = self.open_picker(c, pos)
        self.choose_action(menu, items[key, "outgoing"])
        QTest.keyClick(c, Qt.Key_Right)
        self.assertAlmostEqual(a.outgoing, 0.1)
        self.assertEqual(a.p, anchor)
        e.undo.click()
        self.assertEqual(e.part, "outgoing")
        self.assertEqual(e.board.slices[2].points["Deck 1"].outgoing, 0)
        e.redo.click()
        self.assertAlmostEqual(e.board.slices[2].points["Deck 1"].outgoing, 0.1)

    def test_passive_guards_and_reactivation(self):
        e = self.e
        for name in (DECK, APEX, BASE):
            e.select((SECTION, name, 2))
            self.assertEqual(e.mode.isEnabled(), name != APEX)
            self.assertEqual(e.mode.findText("Passive"), -1)
            self.assertEqual(e.mode.findText("Continuous"), -1)
        for view, name in ((TOP, APEX), (SIDE, DECK), (SIDE, BASE)):
            for index in (0, len(e.board.curve(name, view)) - 1):
                e.select((view, name, index))
                self.assertEqual(e.mode.findText("Passive"), -1)
                self.assertIn("active point on each side", e.mode.toolTip())
        original = deepcopy(e.board.slices)
        with patch("boardlab.views.main_window.QMessageBox.warning") as warning:
            e.mode.textActivated.emit("Passive")
            self.assertIn("active point on each side", warning.call_args.args[-1])
        self.assertEqual(e.board.slices, original)
        self.assertFalse(e.history.past)
        e.select((SECTION, "Rail", 2))
        passive = e.mode.model().item(e.mode.findText("Passive"))
        self.assertTrue(passive.isEnabled())
        e.mode.textActivated.emit("Passive")
        self.assertEqual(e.mode.currentText(), "Passive")
        joined = deepcopy(e.board.slices)
        e.mode.textActivated.emit("Angular")
        self.assertEqual(e.mode.currentText(), "Angular")
        for p, q in zip(joined[2].curve, e.board.slices[2].curve):
            self.assertEqual(p.p, q.p)
            for side in ("incoming", "outgoing"):
                self.assertEqual(p.segment(side), q.segment(side))
        e.undo.click()
        self.assertEqual(e.board.slices, joined)
        e.undo.click()
        self.assertEqual(e.board.slices, original)
        e.redo.click()
        self.assertEqual(e.board.slices, joined)

    def test_missing_handles_never_offered(self):
        e = self.e
        c = e.views[TOP]
        i = e.board.insert_projection_knot(APEX, TOP, 400)
        e.rebuild()
        a = e.board.curve(APEX, TOP)[i]
        e.select((TOP, APEX, i))
        self.assertEqual(e.mode.findText("No tangents"), -1)
        e.mode.textActivated.emit("Passive")
        self.assertEqual(e.mode.currentText(), "Passive")
        self.assertFalse(any(field.isEnabled() for field in e.fields.values()))
        e.deselect()
        self.app.processEvents()
        self.assertEqual([part for _, part, _ in c.nearby(c.screen(a.p))], ["anchor"])

    def test_remove_slice_menus(self):
        e = self.e
        e.absolute.click()
        e.overlay.click()
        for view in (TOP, SIDE, SECTION):
            e.set_station(2)
            e.select((SECTION, "Rail", 2), "incoming")
            before = e.history.snapshot()
            c = e.views[view]
            pos = c.screen(975 if view != SECTION else 100 + 35j).toPoint()
            menu, items = self.open_picker(c, pos, Qt.RightButton)
            self.choose_action(menu, items["remove_slice", 2])
            self.assertEqual(e.stations.count(), 4)
            self.assertIsNone(e.part)
            self.assertEqual(e.station, 1)
            self.assertEqual(len(e.past), 1)
            e.undo.click()
            self.assertEqual(e.board.slices, before[0].slices)
            self.assertEqual(e.board.longitudinal, before[0].longitudinal)
            self.assertEqual((e.key, e.station, e.part), (before.key, before.station, before.part))
            e.redo.click()
            self.assertEqual(e.stations.count(), 4)
            e.undo.click()

    def test_keep_selected_slice_and_protect_ends(self):
        e = self.e
        e.set_station(4)
        c = e.views[TOP]
        menu, items = self.open_picker(c, c.screen(1950).toPoint(), Qt.RightButton)
        self.assertFalse(any(k[0] == "remove_slice" for k in items))
        menu.close()
        e.remove_slice_at(1)
        self.assertEqual(e.station, 3)
        self.assertEqual(e.key, (SECTION, "Deck 1", 3))
        self.assertEqual(e.board.slices[e.station].x, 1950)
        e.remove_slice_at(1)
        e.set_station(1)
        c = e.views[SECTION]
        menu, items = self.open_picker(c, c.screen(132 + 20j).toPoint(), Qt.RightButton)
        self.assertFalse(any(k[0] == "remove_slice" for k in items))
        menu.close()

    def test_fields(self):
        e = self.e
        # These assertions check projected X increments.
        e.prefs.along_stringer = False
        e.update_units()
        e.refresh()
        e.matrix.itemAtPosition(3, 3).widget().click()
        self.assertEqual(e.key, (SECTION, "Deck 1", 2))
        e.select((TOP, "Deck 1", 2))
        f = e.fields["anchor", 0]
        f.setFocus()
        f.selectAll()
        QTest.keyClicks(f, "911")
        QTest.keyClick(f, Qt.Key_Return)
        self.assertEqual(e.board.curve("Deck 1", TOP)[2].p.real, 911)
        e.set_station(1)
        self.assertFalse(e.fields["anchor", 0].isEnabled())
        self.assertTrue(e.fields["anchor", 1].isEnabled())
        e.toggle("Deck 1", SIDE, True)
        e.set_station(3)
        self.assertFalse(e.fields["anchor", 1].isEnabled())

    def test_locked_handle(self):
        a = self.e.board.slices[2].points[DECK]
        old = deepcopy(a)
        self.drag((SECTION, DECK, 2), "outgoing", QPoint(12, 11))
        self.assertEqual(a.p, old.p)
        self.assertNotEqual(a.outgoing, old.outgoing)
        self.assertEqual(a.outgoing.imag, 0)

    def test_reflected_paths(self):
        e = self.e
        c = e.views[TOP]
        # Isolate each family, then check the actual painted pixels on each side.
        for name in (APEX, "Rail", "Deck 1"):
            e.hidden = {(TOP, n) for n in e.board.names if n != name}
            img = c.grab().toImage()
            y = value(e.board.curve(name, TOP), 763)
            for sign in (-1, 1):
                pos = c.screen(complex(763, sign * y)).toPoint()
                self.assertGreater(
                    max(img.pixelColor(pos + QPoint(0, k)).blue() for k in range(-2, 3)),
                    90,
                )

    def click_part(self, key, part):
        e = self.e
        c = e.views[key[0]]
        e.select(key)
        self.app.processEvents()
        pos = next(p.toPoint() for k, t, p in c.hits if k == key and t == part)
        QTest.mouseClick(c, Qt.LeftButton, pos=pos)
        self.assertEqual((e.key, e.part), (key, part))
        self.assertTrue(c.hasFocus())
        return c

    def test_keyboard_anchor(self):
        e = self.e
        c = self.click_part((SECTION, "Deck 1", 2), "anchor")
        a = e.board.slices[2].points["Deck 1"]
        before = a.p
        QTest.keyClick(c, Qt.Key_Right)
        QTest.keyClick(c, Qt.Key_Up, Qt.ControlModifier)
        QTest.keyClick(c, Qt.Key_Left, Qt.ShiftModifier)
        QTest.keyClick(c, Qt.Key_Down)
        self.assertAlmostEqual(a.p, before - 0.9 - 0.09j)
        self.assertEqual(len(e.past), 4)
        QTest.keyClick(c, Qt.Key_Z, Qt.ControlModifier)
        self.assertAlmostEqual(e.board.slices[2].points["Deck 1"].p, before - 0.9 + 0.01j)

    def test_keyboard_handle(self):
        e = self.e
        # These assertions check projected X increments.
        e.prefs.along_stringer = False
        e.update_units()
        e.refresh()
        c = self.click_part((TOP, APEX, 2), "incoming")
        a = e.board.curve(APEX, TOP)[-1]
        old = deepcopy(a)
        QTest.keyClick(c, Qt.Key_Left)
        self.assertEqual(a.p, old.p)
        self.assertAlmostEqual(a.incoming, old.incoming - 0.1)
        e.undo.click()
        self.assertEqual(e.part, "incoming")
        self.assertEqual(e.board.curve(APEX, TOP)[-1], old)
        c = self.click_part((SECTION, DECK, 2), "outgoing")
        a = e.board.slices[2].points[DECK]
        old = deepcopy(a)
        QTest.keyClick(c, Qt.Key_Up)
        self.assertEqual(a, old)
        QTest.keyClick(c, Qt.Key_Right)
        self.assertAlmostEqual(a.outgoing, old.outgoing + 0.1)
        self.assertEqual(a.p, old.p)

    def test_keyboard_locks(self):
        e = self.e
        for n in (BASE, DECK, APEX):
            c = self.click_part((SECTION, n, 2), "anchor")
            a = e.board.slices[2].points[n]
            old = a.p
            QTest.keyClick(c, Qt.Key_Left)
            QTest.keyClick(c, Qt.Key_Up)
            self.assertEqual(a.p, old + 0.1j if n == APEX else old)
            self.assertEqual(e.mode.isEnabled(), n != APEX)
            self.assertEqual(e.mode.currentText(), "Vertical" if n == APEX else "Horizontal")
            for axis in (0, 1):
                self.assertEqual(e.fields["anchor", axis].isEnabled(), n == APEX and axis == 1)
                part = "outgoing" if n == DECK else "incoming"
                self.assertEqual(e.fields[part, axis].isEnabled(), axis == int(n == APEX))
        self.assertEqual(len(e.past), 1)

    def test_single_handle_endpoints(self):
        e = self.e

        def choices():
            return [e.mode.itemText(i) for i in range(e.mode.count())]

        for name, part in ((DECK, "outgoing"), (BASE, "incoming")):
            key = SECTION, name, 2
            c = self.click_part(key, part)
            self.assertEqual(choices(), ["Horizontal", "Angular"])
            a = e.board.slices[2].points[name]
            anchor = a.p
            arm = getattr(a, part)
            e.mode.textActivated.emit("Angular")
            self.assertEqual(getattr(a, part), arm)
            self.assertTrue(all(e.fields[part, axis].isEnabled() for axis in (0, 1)))
            self.assertFalse(any(e.fields["anchor", axis].isEnabled() for axis in (0, 1)))
            QTest.keyClick(c, Qt.Key_Up)
            self.assertAlmostEqual(getattr(a, part), arm + 0.1j)
            self.drag(key, part, QPoint(5, -10))
            self.assertGreater(getattr(a, part).imag, 0.1)
            e.fields[part, 1].setText("42")
            e.fields[part, 1].setModified(True)
            e.fields[part, 1].editingFinished.emit()
            self.assertAlmostEqual(a.at(part).imag, 42)
            self.assertEqual(a.p, anchor)
            angled = getattr(a, part)
            e.mode.textActivated.emit("Horizontal")
            self.assertEqual(getattr(a, part), abs(angled))
            self.assertFalse(e.fields[part, 1].isEnabled())
            e.undo.click()
            self.assertEqual(getattr(e.board.slices[2].points[name], part), angled)
            self.assertEqual(e.mode.currentText(), "Angular")
            e.redo.click()
            self.assertEqual(e.mode.currentText(), "Horizontal")
        for view, name in ((TOP, APEX), (SIDE, DECK), (SIDE, BASE), (SIDE, "Rail")):
            if name == "Rail":
                e.toggle(name, view, True)
            original = deepcopy(e.board.curve(name, view))
            for i in (0, len(original) - 1):
                e.select((view, name, i))
                self.assertEqual(e.mode.currentText(), "Angular")
                axis = "Vertical" if view == TOP else "Horizontal"
                self.assertEqual(choices(), ["Angular", axis])
                self.assertIn(f"Angular or {axis}", e.mode.toolTip())
                self.assertFalse(e.fields["outgoing" if i else "incoming", 1].isEnabled())
            e.select((view, name, 1))
            self.assertIn("Continuous", choices())
            self.assertIn("Passive", choices())
            self.assertEqual(e.board.curve(name, view), original)

    def test_endpoint_handle_controls_follow_view_axis(self):
        e = self.e
        e.prefs.along_stringer = False
        for view, name, mode in ((TOP, APEX, "Vertical"), (SIDE, BASE, "Horizontal")):
            for i, part in ((0, "outgoing"), (len(e.board.curve(name, view)) - 1, "incoming")):
                e.select((view, name, i), part)
                e.mode.textActivated.emit(mode)
                self.assertEqual(e.mode.currentText(), mode)
                self.assertEqual(e.fields[part, 0].isEnabled(), view == SIDE)
                self.assertEqual(e.fields[part, 1].isEnabled(), view == TOP)
                point = e.board.curve(name, view)[i]
                old = point.at(part)
                along_x = Qt.Key_Left if i else Qt.Key_Right
                dx = -0.1 if i else 0.1
                blocked, allowed = (along_x, Qt.Key_Up) if view == TOP else (Qt.Key_Up, along_x)
                QTest.keyClick(e.views[view], blocked)
                self.assertEqual(point.at(part), old)
                QTest.keyClick(e.views[view], allowed)
                self.assertAlmostEqual(point.at(part), old + (0.1j if view == TOP else dx))
                e.mode.textActivated.emit("Angular")
                self.assertTrue(all(e.fields[part, axis].isEnabled() for axis in (0, 1)))
                QTest.keyClick(e.views[view], blocked)
                self.assertAlmostEqual(point.at(part), old + 0.1j + dx)

    def test_legacy_side_endpoint_uses_displayed_mode_along_stringer(self):
        e = self.e
        e.prefs.along_stringer = True
        point = e.board.curve(DECK, SIDE)[0]
        point.mode = "Fixed angle"
        point.direction = point.outgoing / abs(point.outgoing)
        e.select((SIDE, DECK, 0), "outgoing")
        self.assertEqual(e.mode.currentText(), "Angular")
        old = point.at("outgoing")
        QTest.keyClick(e.views[SIDE], Qt.Key_Right)
        moved = point.at("outgoing")
        self.assertEqual(moved.imag, old.imag)
        self.assertAlmostEqual(e.display_x(moved.real) - e.display_x(old.real), 0.1)

    def test_overlay_fit_all(self):
        e = self.e
        c = e.views[SECTION]
        e.overlay.click()
        for align in (True, False):
            e.prefs.align = align
            for i in range(5):
                e.set_station(i)
                c.grab()
                self.assertTrue(all(key[2] == i for key, _, _ in c.hits))
                for j, s in enumerate(e.board.slices):
                    for a in s.points.values():
                        p = c.screen(a.p + 1j * c.offset(j))
                        self.assertTrue(c.rect().contains(p.toPoint()))

    def test_scale_and_overlay(self):
        e = self.e
        c = e.views[SECTION]
        e.absolute.click()
        e.overlay.click()
        scale = c.scales()
        p = c.screen(e.board.slices[2].points[BASE].p)
        for i in range(5):
            e.set_station(i)
            self.assertEqual(c.scales(), scale)
            self.assertLess(abs(c.screen(e.board.slices[i].points[BASE].p).y() - p.y()), 1e-7)
        img = c.grab().toImage()
        self.assertEqual(len(c.hits), 7)
        e.overlay.click()
        self.assertNotEqual(img, c.grab().toImage())
        e.absolute.click()
        self.assertGreater(c.scales()[0], scale[0])

    def test_preferences(self):

        from PySide6.QtCore import QSettings, QTimer
        from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox

        e = self.e
        side = e.views[SIDE]
        self.assertEqual(*side.scales())
        old = deepcopy(e.board.slices)

        def set_options():
            dialog = self.app.activeModalWidget()
            u, d, basis, a, mode = dialog.findChildren(QComboBox)
            scale = dialog.findChild(QDoubleSpinBox, "linePercent")
            points = dialog.findChild(QDoubleSpinBox, "linePoints")
            scale.setValue(150)
            points.setValue(0.5)
            mode.setCurrentIndex(1)
            dialog.findChild(QCheckBox).click()
            dialog.findChild(QCheckBox, "showSavedOutline").click()
            basis.setCurrentIndex(1)
            u.setCurrentIndex(3)
            d.setCurrentIndex(2)
            a.setCurrentIndex(1)
            dialog.findChild(QDoubleSpinBox).setValue(2.5)
            dialog.accept()

        with TemporaryDirectory() as tmp:
            path = tmp + "/test.ini"
            e.settings = QSettings(path, QSettings.IniFormat)
            QTimer.singleShot(0, set_options)
            e.preferences()
            self.assertEqual(e.prefs.units, Units(3, 32))
            self.assertEqual(e.board.slices, old)
            self.assertTrue(e.overlay.isChecked())
            self.assertFalse(e.prefs.align)
            self.assertFalse(e.prefs.show_saved_outline)
            self.assertAlmostEqual(side.scales()[1] / side.scales()[0], 2.5)
            e.absolute.click()
            other = Editor(QSettings(path, QSettings.IniFormat))
            self.assertEqual(other.prefs.units, e.prefs.units)
            self.assertTrue(other.prefs.along_stringer)
            self.assertTrue(other.absolute.isChecked())
            self.assertTrue(other.prefs.line_absolute)
            self.assertEqual(other.prefs.line_percent, 150)
            self.assertEqual(other.prefs.line_points, 0.5)
            self.assertEqual(other.prefs.z_factor, 2.5)
            self.assertTrue(other.overlay.isChecked())
            self.assertFalse(other.prefs.align)
            self.assertFalse(other.prefs.show_saved_outline)
            other.close()
            other.settings = e.settings = None

    def test_stringer_fields_and_scan(self):
        e = self.e
        original = deepcopy(e.board)
        top = e.views[TOP]
        screen = top.screen(900 + 40j)
        e.prefs.along_stringer = True
        e.update_units()
        e.select((TOP, APEX, 1))
        self.assertEqual(top.screen(900 + 40j), screen)
        self.assertEqual(original.longitudinal, e.board.longitudinal)
        self.assertEqual(original.slices, e.board.slices)
        self.assertIn("along stringer", e.summary.text())
        x = e.board.slices[2].x
        shown = e.prefs.units.show(e.display_x(x), True)
        self.assertIn(shown, e.stations.itemText(2))
        e.scan(x)
        self.assertEqual(e.measurements[0].text(), shown + " mm")
        e.stop_scan()
        self.assertEqual(e.display_x(100, SECTION), 100)
        for key, part in [
            ((TOP, APEX, 1), "anchor"),
            ((SIDE, BASE, 1), "anchor"),
            ((SIDE, BASE, 1), "incoming"),
        ]:
            e.select(key, part)
            f = e.fields[part, 0]
            self.assertTrue(f.isEnabled())
            f.setModified(True)
            e.commit(part, 0)
            self.assertFalse(e.past)
            desired = float(f.text()) + 2
            f.setText(str(desired))
            f.setModified(True)
            e.commit(part, 0)
            self.assertAlmostEqual(float(f.text()), desired, places=3)
            self.assertIn(e.prefs.units.show(e.display_x(x), True), e.stations.itemText(2))
            e.travel(False)
            self.assertEqual(e.board.longitudinal, original.longitudinal)
            self.assertIn(shown, e.stations.itemText(2))

    def test_stringer_insert_and_nudge(self):

        e = self.e
        e.prefs.along_stringer = True
        e.update_units()
        e.select((TOP, APEX, 0))
        with patch("boardlab.views.main_window.QInputDialog.getText", return_value=("475", True)):
            e.new_anchor()
        pt = e.board.curve(APEX, TOP)[1]
        self.assertAlmostEqual(e.display_x(pt.p.real), 475)
        QTest.keyClick(e.views[TOP], Qt.Key_Right)
        self.assertAlmostEqual(e.display_x(pt.p.real), 475.1)

    def test_line_width_preview_cancel(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QComboBox, QDoubleSpinBox

        e = self.e
        observed = []
        before = [v.grab().toImage() for v in e.views.values()]

        def preview():
            dialog = self.app.activeModalWidget()
            scale = dialog.findChild(QDoubleSpinBox, "linePercent")
            points = dialog.findChild(QDoubleSpinBox, "linePoints")
            scale.setValue(200)
            for view, img in zip(e.views.values(), before):
                observed.append(view.line_width(1.2) == 2.4 and view.grab().toImage() != img)
            dialog.findChildren(QComboBox)[-1].setCurrentIndex(1)
            points.setValue(2)
            for view in e.views.values():
                observed.append(view.line_width(1) == view.line_width(2) == view.logicalDpiY() / 36)
            dialog.reject()

        QTimer.singleShot(0, preview)
        e.preferences()
        self.assertEqual(observed, [True] * 6)
        self.assertEqual(
            (e.prefs.line_absolute, e.prefs.line_percent, e.prefs.line_points), (False, 100, 1)
        )
        self.assertEqual(before, [v.grab().toImage() for v in e.views.values()])

    def test_round_trip_field(self):
        e = self.e
        a = e.board.slices[2].points["Deck 1"]
        old = a.p
        f = e.fields["anchor", 0]
        for i in range(4):
            e.prefs.units = Units(i)
            e.update_units()
            e.refresh()
            f.setModified(True)
            e.commit("anchor", 0)
            self.assertEqual(a.p, old)
        self.assertFalse(e.past)
        f.setText("7 3/8")
        f.setModified(True)
        e.commit("anchor", 0)
        self.assertAlmostEqual(a.p.real, 7.375 * 25.4)
        self.assertEqual(a.p.imag, old.imag)
