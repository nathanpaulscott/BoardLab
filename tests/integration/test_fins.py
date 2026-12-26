"""Hardware regression checks using the public template, without private source files."""

import os
import unittest
from dataclasses import replace
from math import atan, tan
from unittest.mock import patch
from xml.etree import ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from boardlab.io.s3dx import digest, load_s3dx, save_s3dx
from boardlab.io.shape3d import export_shape, load_shape
from boardlab.model.bezier import value
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, SIDE, TOP
from boardlab.model.fins import half_width, starter, underside
from boardlab.units import Units
from boardlab.views.dialogs.fins import FinDialog, manage
from boardlab.views.main_window import Editor


class FinTests(unittest.TestCase):
    def setUp(self):
        self.b = Board()
        self.b.fin_boxes = [starter(self.b, pair) for pair in (False, True)]

    def test_mounted(self):
        b = self.b
        centre, pair = b.fin_boxes
        self.assertEqual(centre.lateral(b), 0)
        self.assertAlmostEqual(
            underside(b, centre.x, 0), value(b.curve(BASE, SIDE), centre.x), places=5
        )
        ref, c, _ox, _oy = pair.surface(b)
        self.assertAlmostEqual(ref[1], half_width(b, pair.x) - 35.36)
        self.assertAlmostEqual(c[2], underside(b, *c[:2]))
        self.assertAlmostEqual(pair.convergence(b) * tan(pair.toe), ref[1])
        self.assertIsNone(replace(pair, toe=0).convergence(b))
        with self.assertRaises(ValueError):
            replace(pair, offset=500).surface(b)
        self.assertTrue(replace(centre, x=2).overhangs(b))
        self.assertFalse(pair.overhangs(b))

    def test_rail_lock(self):
        b = self.b
        f = b.fin_boxes[1]
        y = f.lateral(b)
        fixed = replace(f, rail=False, offset=y)
        for cp in b.curve(APEX, TOP):
            cp.p += 10j
        self.assertAlmostEqual(f.lateral(b), y + 10)
        self.assertEqual(fixed.lateral(b), y)

    def test_native_and_standard(self):
        b = self.b
        for n in range(4):
            data = save_s3dx(b)
            again, _, warning = load_s3dx(data)
            self.assertIsNone(warning)
            self.assertEqual(again.fin_boxes, b.fin_boxes)
            self.assertEqual(save_s3dx(again), data)
            self.assertEqual(
                len(load_s3dx(data, standard_only=True)[0].fin_boxes), len(b.fin_boxes)
            )
            b = again
            if n == 0:
                b.fin_boxes.pop(0)
            elif n == 1:
                b.fin_boxes.append(replace(starter(b, True), x=480))
            else:
                b.fin_boxes.clear()

    def test_opaque_fitting_and_unchanged_metadata(self):
        root = ET.fromstring(export_shape(self.b))
        node = root.find("Board")
        node.find("Box_0/Box/Style").text = "99"
        node.find("Box_1/Box/CutCNC").text = "1"
        ET.SubElement(node.find("Box_1/Box"), "Custom").text = "keep"
        b = load_shape(ET.tostring(root))
        self.assertEqual(len(b.fin_boxes), 1)
        b.fin_boxes[0] = replace(b.fin_boxes[0], name="New name")
        saved = ET.fromstring(save_s3dx(b)).find("Board")
        self.assertEqual(saved.findtext("Box_1/Box/CutCNC"), "1")
        self.assertEqual(saved.findtext("Box_1/Box/Custom"), "keep")
        b.fin_boxes.clear()
        saved = ET.fromstring(export_shape(b)).find("Board")
        self.assertEqual(saved.findtext("Nb_Boxes"), "1")
        self.assertEqual(digest(saved.find("Box_0")), digest(node.find("Box_0")))

    def test_fin_only_change(self):
        raw = export_shape(self.b)
        b = load_shape(raw)
        f = b.fin_boxes[1]
        b.fin_boxes[1] = replace(f, toe=0, x=310)
        a = ET.fromstring(raw).find("Board")
        c = ET.fromstring(export_shape(b)).find("Board")
        self.assertEqual(c.findtext("Box_1/Box/PointRef/Point3d/x"), "31.0")
        self.assertIsNone(c.find("Box_1/Box/PtConvergence"))
        self.assertEqual(c.findtext("Box_1/Box/CutCNC"), "0")
        for e in (a, c):
            e.remove(e.find("Box_1"))
        self.assertEqual(digest(a), digest(c))


class FinWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor(initial_board=Board())
        self.addCleanup(self.e.close)

    def test_history(self):
        e = self.e
        before = e.files.state()
        views = {v: canvas.grab().toImage() for v, canvas in e.views.items()}

        def accept(d):
            d.add(False)
            d.add(True)
            d.grab()
            return 1

        with patch.object(FinDialog, "exec", accept):
            manage(e)
        self.assertNotEqual(e.files.state(), before)
        self.assertEqual(len(e.board.fin_boxes), 2)
        for v, c in e.views.items():
            self.assertEqual(views[v] != c.grab().toImage(), v == TOP)
        e.travel(False)
        self.assertEqual(e.files.state(), before)
        e.travel(True)
        self.assertEqual(len(e.board.fin_boxes), 2)

    def test_linked_readings(self):
        d = FinDialog(self.e)
        d.add(True)

        def type_value(k, v):
            d.fields[k].setText(v)
            d.edit(k)

        type_value("shift", "5")
        self.assertAlmostEqual(d.current.toe, atan(5 / 101.6))
        type_value("convergence", "3000")
        self.assertAlmostEqual(d.current.convergence(self.e.board), 3000)
        y = d.current.lateral(self.e.board)
        d.rail.click()
        self.assertAlmostEqual(d.current.offset, y)
        type_value("toe", "0")
        self.assertEqual(d.fields["convergence"].text(), "Parallel")
        type_value("width", "-1")
        self.assertFalse(d.buttons.button(QDialogButtonBox.Ok).isEnabled())
        d.reject()
        self.assertFalse(self.e.board.fin_boxes)

    def test_fractional_editor(self):
        self.e.prefs.units = Units(3, 64)
        d = FinDialog(self.e)
        d.add(True)
        x = d.current.x
        d.fields["shift"].setText("3/16")
        d.edit("shift")
        self.assertAlmostEqual(d.current.toe, atan(3 / 64))
        self.assertEqual(x, d.current.x)
        d.delete()
        self.assertFalse(d.groups)
