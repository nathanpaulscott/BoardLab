import os
import unittest
from copy import deepcopy
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QPushButton,
)

from boardlab.application import BoardLabApplication
from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.io.shape3d import export_shape, load_shape
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from boardlab.views.main_window import Editor


class Geometry(unittest.TestCase):
    def test_scaled_paste(self):
        b = Board()
        b.set_projection_editable("Rail", TOP, True)
        b.set_projection_editable("Deck 1", SIDE, True)
        src = deepcopy(b.slices[2].points)
        dst = b.slices[0].points
        old = deepcopy(dst)
        src["Rail"].p += 10 + 4j
        src["Deck 1"].p += 15 + 3j
        src[APEX].p += 2j
        src[APEX].mode = "Angular"
        src[DECK].outgoing = 22 + 4j
        src[BASE].incoming = 14 - 3j
        b.paste_profile(src, 0)

        def scale(z):
            return complex(
                z.real * 38 / src[APEX].p.real,
                z.imag * 14 / (src[DECK].p - src[BASE].p).imag,
            )

        modes = {APEX: "Vertical", DECK: "Angular", BASE: "Angular"}
        for n in b.names:
            p = dst[n]
            y, z = b.locks(SECTION, n, 0)
            wanted = 55j + scale(src[n].p - src[BASE].p)
            self.assertAlmostEqual(p.p.real, old[n].p.real if y else wanted.real)
            self.assertAlmostEqual(p.p.imag, old[n].p.imag if z else wanted.imag)
            self.assertEqual(p.mode, modes.get(n, src[n].mode))
            for key in ("incoming", "outgoing"):
                v = getattr(src[n], key)
                if v is not None:
                    self.assertAlmostEqual(getattr(p, key), scale(v))

    def test_bad_profiles(self):
        b = Board()
        s = deepcopy(b.slices[1].points)
        s[APEX].p = 0j
        with self.assertRaises(ValueError):
            b.paste_profile(s, 2)
        del s["Rail"]
        with self.assertRaises(ValueError):
            b.paste_profile(s, 2)

    def test_paste_rejects_reordered_curves(self):
        app = BoardLabApplication(initial_board=Board())
        app.editing.insert_curve("Rail", "Channel", 0.7)
        app.editing.copy_profile()
        app.history.undo()
        app.editing.insert_curve(DECK, "Channel", 0.3)
        before = deepcopy(app.document.board.slices)
        with self.assertRaisesRegex(ValueError, "same order"):
            app.editing.paste_profile()
        self.assertEqual(app.document.board.slices, before)

    def test_paste_matches_ordered_names_across_boards(self):
        source, target = Board(), Board()
        source.insert_longitudinal_curve("Rail", "Channel", 0.7)
        target.insert_longitudinal_curve("Rail", "Channel", 0.3)
        src, dst = source.slices[2].points, target.slices[2].points
        self.assertNotEqual(src["Channel"].p, dst["Channel"].p)
        target.paste_profile(src, 2)
        self.assertAlmostEqual(dst["Channel"].p, src["Channel"].p)

    def test_project(self):
        b = Board()
        b.set_projection_editable("Rail", TOP, True)
        b.set_tangent_auto(TOP, "Rail", False)
        b.set_projection_editable("Rail", TOP, False)
        new = load_s3dx(save_s3dx(b))[0]
        self.assertEqual(new.slices, b.slices)
        self.assertEqual(new.longitudinal, b.longitudinal)

    def test_exchange(self):
        b = Board()
        b.insert_longitudinal_curve("Rail", "Bot 1")
        b.set_projection_editable("Bot 1", TOP, True)
        raw = export_shape(b)
        b = load_shape(raw)
        self.assertEqual(export_shape(b), raw)
        b.insert_slice(1100)
        b.change((SECTION, "Rail", 2), "anchor", 201 + 7j)
        b.paste_profile(b.slices[2].points, 1)
        c = load_shape(export_shape(b))
        self.assertEqual(b.names, c.names)
        self.assertIn(TOP, c.longitudinal["Bot 1"].editable)
        for a, s in zip(b.slices, c.slices, strict=True):
            for n in b.names:
                for part in ("anchor", "incoming", "outgoing"):
                    self.assertAlmostEqual(a.points[n].at(part), s.points[n].at(part))

    def test_unknown_xml_preserved(self):
        raw = export_shape(Board()).replace(b"</Board>", b"<Other>keep</Other></Board>")
        b = load_shape(raw)
        b.remove_slice(2)
        self.assertIn(b"<Other>keep</Other>", export_shape(b))

    @unittest.skipUnless(find_spec("OCP") and find_spec("scipy"), "optional CAD libraries")
    def test_dense_guide_spacing(self):
        import numpy as np
        from scipy.interpolate import make_interp_spline

        from boardlab.io.freecad_export import dense_tracks, interior_tracks, rail, surface_fit

        b = Board()
        fit = surface_fit(b)
        for count in (3, 5, 20):
            tracks = list(dense_tracks(fit, b.names, count))
            self.assertEqual(len(tracks), count)
            for i, name in enumerate(b.names):
                if count < 5 and name not in (DECK, BASE, APEX):
                    continue
                t, p, _ = next(row for row in tracks if row[2] == name)
                np.testing.assert_array_equal(t, fit.t)
                np.testing.assert_array_equal(p, rail(fit.c, i))
        # Straight transverse spans with varying handles must yield straight
        # longitudinal lines even though the Bezier parameter speed changes.
        x = np.linspace(0, 1000, 51)
        data = np.zeros((len(x), 1, 4, 3))
        data[:, 0, :, 0] = x[:, None]
        data[:, 0, 1, 1] = 30 + 25 * np.sin(x / 90)
        data[:, 0, 2, 1] = 70 + 20 * np.sin(x / 90)
        data[:, 0, 3, 1] = 100
        curves = interior_tracks(make_interp_spline(x, data), 0, 4)
        pts = curves(np.linspace(0, 1000, 201))
        self.assertLess(np.abs(pts[:, :, 1] - [25, 50, 75]).max(), 0.003)

    @unittest.skipUnless(find_spec("OCP") and find_spec("scipy"), "optional CAD libraries")
    def test_cad(self):
        from boardlab.io.freecad_export import export_fc

        solids = []
        for i in range(3):
            with ZipFile(BytesIO(export_fc(Board(), i, n=9, m=12, nx=20, segments=4))) as z:
                self.assertIsNone(z.testzip())
                doc = ET.fromstring(z.read("Document.xml"))
                self.assertEqual(len(doc.find("Objects")), [13, 24, 1][i])
                if i != 2:
                    solids.append(z.read("Feature0001.Shape.brp"))
                else:
                    self.assertIn("MeshKernel.bms", z.namelist())
        self.assertEqual(*solids)


class Startup(unittest.TestCase):
    def test_nfb_template_save_reset_and_undo(self):
        app = QApplication.instance() or QApplication([])
        template = Path(__file__).resolve().parents[2] / "examples" / "NFB-v4.s3dx"
        raw = template.read_bytes()
        expected = load_shape(raw)
        e = Editor()
        self.addCleanup(e.close)
        e.show()
        app.processEvents()
        self.assertEqual(e.board.source, raw)
        self.assertEqual(len(e.board.slices), len(expected.slices))
        self.assertEqual(e.station, len(expected.slices) // 2)
        self.assertEqual(e.board.names, expected.names)
        self.assertEqual(e.board.length, expected.length)
        self.assertFalse(e.app.documents.dirty)
        self.assertFalse(e.history.past)
        self.assertIsNone(e.files.path)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "my-copy.s3dx"
            with patch.object(e.files, "destination", return_value=path):
                self.assertTrue(e.files.save())
            saved, _, warning = load_s3dx(path.read_bytes())
            self.assertIsNone(warning)
            self.assertEqual(saved.longitudinal, e.board.longitudinal)
            self.assertEqual(saved.slices, e.board.slices)
            e.app.editing.scale_board(1.05)
            length = e.board.length
            e.reset()
            self.assertIsNone(e.files.path)
            self.assertEqual(e.board.slices, saved.slices)
            self.assertEqual(e.station, len(expected.slices) // 2)
            e.history.undo()
            self.assertEqual(e.board.length, length)
            self.assertEqual(template.read_bytes(), raw)


class UI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor(initial_board=Board())
        self.e.show()
        self.app.processEvents()

    def tearDown(self):
        self.e.close()

    def test_keys(self):
        e = self.e
        c = e.views[SECTION]
        e.board.slices[2].points["Rail"].p += 3j
        QTest.mouseClick(c, Qt.LeftButton, pos=QPoint(15, 35))
        QTest.keyClick(c, Qt.Key_C, Qt.ControlModifier)
        self.assertIsNotNone(e.profile)
        e.set_station(1)
        prev = deepcopy(e.board.slices)
        QTest.keyClick(c, Qt.Key_V, Qt.ControlModifier)
        self.assertNotEqual(e.board.slices, prev)
        e.travel(False)
        self.assertEqual(e.board.slices, prev)

    def test_menu(self):
        e = self.e
        c = e.views[SECTION]
        QTest.mouseClick(c, Qt.RightButton, pos=QPoint(10, 40))
        menu = self.app.activePopupWidget()
        self.assertFalse(menu.actions()[1].isEnabled())
        menu.actions()[0].trigger()
        menu.close()
        self.assertIsNotNone(e.profile)

    def test_scan(self):
        e = self.e
        c = e.views[SECTION]
        e.prefs.follow_bottom = True
        e.scan(10)
        y = c.screen(e.preview.points[BASE].p).y()
        e.scan(1220)
        self.assertAlmostEqual(y, c.screen(e.preview.points[BASE].p).y())
        e.stop_scan()
        e.prefs.follow_bottom = False
        e.scan(90)
        center = c.center
        e.scan(855)
        self.assertEqual(c.center, center)

    def test_local_style(self):
        e = self.e
        e.styles["Rail"] = {"color": "#123456"}

        def modify():
            d = self.app.activeModalWidget()
            d.findChild(QDoubleSpinBox).setValue(3)
            d.accept()

        QTimer.singleShot(0, modify)
        e.matrix.itemAtPosition(5, 0).widget().click()
        self.assertEqual(e.styles["Rail"]["width"], 3)

        def clear():
            d = self.app.activeModalWidget()
            next(c for c in d.findChildren(QCheckBox) if "Clear all" in c.text()).click()
            d.accept()

        QTimer.singleShot(0, clear)
        e.preferences()
        self.assertEqual(e.styles["Rail"], {"color": "#123456"})

        def reset():
            d = self.app.activeModalWidget()
            next(c for c in d.findChildren(QPushButton) if "Reset" in c.text()).click()
            d.accept()

        QTimer.singleShot(0, reset)
        e.curve_style("Rail")
        self.assertNotIn("Rail", e.styles)

    def test_files(self):
        e = self.e
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.s3dx"
            e.files.path = p
            e.files.save()
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(p), "")):
                e.files.open()
            self.assertEqual(e.board.slices, Board().slices)

    def test_measurement_preference_and_files(self):
        from PySide6.QtCore import QSettings

        from boardlab.io.s3dx import load_s3dx

        e = self.e
        with TemporaryDirectory() as tmp:
            settings = QSettings(tmp + "/prefs.ini", QSettings.IniFormat)
            self.assertTrue(e.prefs.along_stringer)
            settings.setValue("alongStringer", False)
            other = Editor(settings)
            self.assertFalse(other.prefs.along_stringer)
            other.close()
            native = Path(tmp) / "native.s3dx"
            plain = Path(tmp) / "plain.s3dx"
            e.board = load_shape(export_shape(Board()))
            for enabled in (False, True):
                e.prefs.along_stringer = enabled
                with patch.object(e.files, "destination", return_value=native):
                    self.assertTrue(e.files.save(as_new=not enabled))
                with patch.object(e.files, "destination", return_value=plain):
                    e.files.export(False)
                for path in (native, plain):
                    root = ET.parse(path)
                    self.assertEqual(root.findtext("Board/StringerMeasurement"), str(int(enabled)))
                    board, _, warning = load_s3dx(path.read_bytes())
                    self.assertIsNone(warning)
                    self.assertEqual(board.slices, e.board.slices)
