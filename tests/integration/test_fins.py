"""Hardware regression checks using the public template, without private source files."""

import os
import unittest
from copy import deepcopy
from dataclasses import replace
from math import atan, tan
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from boardlab.application import BoardLabApplication
from boardlab.controllers.document import default_board
from boardlab.io.s3dx import digest, load_s3dx, save_s3dx
from boardlab.io.shape3d import export_shape, load_shape, parse
from boardlab.model.bezier import value
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, SIDE, TOP
from boardlab.model.fins import half_width, starter, underside
from boardlab.units import Units
from boardlab.views.dialogs.fins import FinDialog, manage
from boardlab.views.main_window import Editor
from tests.fixtures import LEGACY_BOARD


class FinTests(unittest.TestCase):
    def setUp(self):
        template = patch("boardlab.controllers.document.DEFAULT_BOARD", LEGACY_BOARD)
        template.start()
        self.addCleanup(template.stop)
        self.b = Board()
        self.b.fin_boxes = [starter(self.b, pair) for pair in (False, True)]

    def test_legacy_thruster(self):
        b = default_board()
        centre, pair = b.fin_boxes
        self.assertEqual((centre.name, centre.pair, centre.toe), ("Fin_center", False, 0))
        self.assertAlmostEqual(centre.x, 65.49784)
        self.assertTrue(pair.pair)
        self.assertAlmostEqual(pair.x, 258.93176)
        self.assertAlmostEqual(pair.lateral(b), 173.05585)
        self.assertAlmostEqual(pair.convergence(b), 3315.89063)
        for f in b.fin_boxes:
            self.assertEqual((f.length, f.width, f.height, f.radius), (149, 31, 16, 15.5))
            self.assertEqual((f.dx, f.dy, f.fin_length), (0, 0, 118))
            self.assertFalse(f.overhangs(b))
        data = save_s3dx(b)
        node = ET.fromstring(data).find("Board")
        self.assertEqual(node.findtext("Nb_of_fins_systems"), "0")
        self.assertIsNone(node.find("Fin_System_0"))
        self.assertEqual(node.findtext("Nb_Boxes"), "2")
        self.assertEqual(node.findtext("Box_1/Box/CutCNC"), "0")
        self.assertEqual(node.findtext("Box_0/Box/PointRef/Point3d/z"), "5.151720")
        self.assertEqual(node.findtext("Box_1/Box/PointRef/Point3d/z"), "2.798594")
        self.assertAlmostEqual(float(node.findtext("Box_1/Box/AngleOz")), pair.toe)
        basic = load_shape(data)
        self.assertEqual(len(basic.fin_boxes), 2)
        self.assertAlmostEqual(basic.fin_boxes[1].centre(basic), pair.centre(b))
        restored, _, warning = load_s3dx(data)
        self.assertIsNone(warning)
        self.assertEqual(restored.fin_boxes, b.fin_boxes)
        self.assertEqual(save_s3dx(restored), data)
        b.fin_boxes = [replace(pair, x=290, toe=0)]
        saved = load_shape(export_shape(b))
        self.assertEqual([(f.x, f.toe) for f in saved.fin_boxes], [(290, 0)])
        b.fin_boxes.clear()
        self.assertFalse(load_shape(export_shape(b)).fin_boxes)

    def test_initial_fit_preserves_source_geometry_and_machining_fields(self):
        # Use a public board with absent longitudinal definitions and modern
        # boxes. Its imported heights and angles differ from BoardLab estimates.
        app = BoardLabApplication(interpolation="solver")
        root = parse(export_shape(app.document.board))
        source = root.find("Board")
        pair = source.find("Box_1/Box")
        self.assertEqual(pair.findtext("PointRef/Point3d/z"), "2.798594")
        pair.find("CutCNC").text = "1"
        pair.find("AngleOx").text = "0.0330"
        pair.find("AngleOy").text = "-0.0520"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "import.s3dx"
            path.write_bytes(ET.tostring(root))
            self.assertIsNone(app.documents.open(path))
        b = app.document.board
        self.assertFalse(app.documents.dirty)
        self.assertEqual(digest(parse(export_shape(b)).find("Board")), digest(source))
        data = save_s3dx(b)
        self.assertEqual(digest(parse(data).find("Board")), digest(source))
        again, _, warning = load_s3dx(data)
        self.assertIsNone(warning)
        self.assertEqual(save_s3dx(again), data)
        # Freezing the handles is a native ownership change, not a shape edit.
        self.assertTrue(b.projection("Rail", TOP).tangent_auto)
        app.editing.auto_tangents(TOP, "Rail", False)
        frozen = save_s3dx(b)
        self.assertEqual(digest(parse(frozen).find("Board")), digest(source))
        self.assertFalse(load_s3dx(frozen)[0].projection("Rail", TOP).tangent_auto)
        # A genuine geometry change must invalidate the imported mounting.
        app.editing.scale_board(1.02)
        changed = parse(export_shape(app.document.board)).find("Board/Box_1/Box")
        self.assertEqual(changed.findtext("CutCNC"), "0")
        self.assertNotEqual(changed.findtext("PointRef/Point3d/z"), "2.798594")
        app.history.undo()
        reverted = parse(export_shape(app.document.board)).find("Board")
        self.assertEqual(digest(reverted), digest(source))

    def test_unsupported_legacy_placements_are_left_in_source(self):
        root = parse(LEGACY_BOARD.read_bytes())
        node = root.find("Board")
        ET.SubElement(node.find("Fin_System_0/Box"), "RefPointCenter").text = "1"
        node.find("Fin_System_1/Box/Ref_point/Point3d/y").text = "28"
        b = load_shape(ET.tostring(root))
        self.assertFalse(b.fin_boxes)
        saved = parse(export_shape(b)).find("Board")
        for tag in ("Fin_System_0", "Fin_System_1"):
            self.assertEqual(digest(saved.find(tag)), digest(node.find(tag)))

    def test_mixed_families_and_opaque_legacy_box(self):
        root = parse(LEGACY_BOARD.read_bytes())
        node = root.find("Board")
        modern = ET.fromstring(export_shape(default_board())).find("Board/Box_0")
        node.append(modern)
        node.find("Nb_Boxes").text = "1"
        opaque = deepcopy(node.find("Fin_System_0"))
        opaque.tag = "Fin_System_2"
        opaque.find("Box/Style").text = "99"
        node.append(opaque)
        b = load_shape(ET.tostring(root))
        self.assertEqual([f.pair for f in b.fin_boxes], [False, True])
        saved = ET.fromstring(export_shape(b)).find("Board")
        self.assertEqual(saved.findtext("Nb_Boxes"), "2")
        self.assertEqual(saved.findtext("Fin_System_0/Box/Style"), "99")
        self.assertEqual(saved.findtext("Nb_of_fins_systems"), "1")

    def test_older_native_snapshot_without_legacy_fins(self):
        root = ET.fromstring(save_s3dx(default_board(), {"Rail": {"width": 2}}))
        old = parse(LEGACY_BOARD.read_bytes()).find("Board")
        root.remove(root.find("Board"))
        root.insert(0, old)
        ext = root.find("BoardLab")
        model = ext.find("Model")
        model.find("FinBoxes").clear()
        ext.set("modelHash", digest(model))
        ext.set("boardHash", digest(old))
        b, styles, warning = load_s3dx(ET.tostring(root))
        self.assertIsNone(warning)
        self.assertEqual(styles["Rail"]["width"], 2)
        self.assertEqual(len(b.fin_boxes), 2)
        self.assertEqual(load_s3dx(save_s3dx(b))[0].fin_boxes, b.fin_boxes)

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

        self.assertFalse(d.fields["toe"].styleSheet())
        for key in ("shift", "fin_length", "convergence"):
            self.assertTrue(d.fields[key].styleSheet())
            self.assertTrue(d.fields[key].isEnabled())
        type_value("fin_length", "101.6")
        self.assertFalse(d.fields["fin_length"].styleSheet())
        type_value("shift", "5")
        self.assertFalse(d.fields["shift"].styleSheet())
        self.assertTrue(d.fields["toe"].styleSheet())
        self.assertAlmostEqual(d.current.toe, atan(5 / 101.6))
        type_value("convergence", "3000")
        self.assertEqual(d.convergence_feet.text(), f"({self.e.prefs.units.feet_inches(3000)})")
        self.assertFalse(d.fields["convergence"].styleSheet())
        self.assertAlmostEqual(d.current.convergence(self.e.board), 3000)
        y = d.current.lateral(self.e.board)
        d.rail.click()
        self.assertAlmostEqual(d.current.offset, y)
        type_value("toe", "0")
        self.assertEqual(d.convergence_feet.text(), "")
        self.assertEqual(d.fields["convergence"].text(), "Parallel")
        type_value("width", "-1")
        self.assertFalse(d.buttons.button(QDialogButtonBox.Ok).isEnabled())
        d.reject()
        self.assertFalse(self.e.board.fin_boxes)

    def test_fractional_editor(self):
        self.e.prefs.units = Units(3, 64)
        d = FinDialog(self.e)
        d.add(True)
        d.fields["convergence"].setText("122 57/64")
        d.edit("convergence")
        self.assertEqual(d.convergence_feet.text(), "(10\u2032 2 57/64\u2033)")
        x = d.current.x
        d.fields["shift"].setText("3/16")
        d.edit("shift")
        self.assertAlmostEqual(d.current.toe, atan(3 / 64))
        self.assertEqual(x, d.current.x)
        d.delete()
        self.assertFalse(d.groups)
