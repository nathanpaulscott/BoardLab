"""Exercise comparison-board drawing, interaction and file isolation."""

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
from boardlab.io.shape3d import export_shape
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, SECTION, SIDE, TOP
from boardlab.views.dialogs.ghost import GhostDialog
from boardlab.views.main_window import Editor


class GhostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.native = Path(folder.name) / "native.s3dx"
        board = Board()
        self.native.write_bytes(save_s3dx(board))
        self.plain = Path(folder.name) / "plain.s3dx"
        self.plain.write_bytes(export_shape(board))
        self.e = Editor(initial_board=Board())
        self.e.resize(1400, 950)
        self.e.show()
        self.e.activateWindow()
        self.app.processEvents()
        self.g = self.e.ghost
        self.g.load(self.native)
        self.app.processEvents()

    def tearDown(self):
        self.e.close()
        self.e.deleteLater()
        self.app.processEvents()

    def test_default_appearance(self):
        self.assertEqual(self.g.colour, "#848c93")
        self.assertEqual(self.g.width, 0.7)
        self.assertEqual(self.g.opacity, 50)

    def test_load_and_settings(self):
        e, g = self.e, self.g
        board, path = e.board, e.files.path
        before = save_s3dx(board, e.styles)
        dialog = GhostDialog(g)
        dialog.show()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.plain), "")):
            dialog.choose()
        self.assertIsNot(board, g.board)
        self.assertEqual(g.path, self.plain)
        grid = dialog.scroll.widget().layout()
        self.assertFalse(grid.itemAtPosition(g.board.names.index(BASE) + 1, 1).widget().isEnabled())
        grid.itemAtPosition(g.board.names.index(APEX) + 1, 1).widget().click()
        self.assertEqual(g.hidden, {(TOP, APEX)})
        self.assertFalse(e.hidden)
        dialog.close()
        self.app.processEvents()
        self.assertEqual(len(e.views[TOP].ghost_paths), 4)
        self.assertEqual(len(e.views[SIDE].ghost_paths), 5)
        g.move(TOP, 30 + 7j)
        g.move(SIDE, 10 - 3j)
        old = g.board
        with self.assertRaises(ValueError):
            g.load(Path(__file__).resolve().parents[2] / "boardlab/io/blank.xml")
        self.assertIs(old, g.board)
        self.assertEqual(g.xyz, (40, 7, -3))
        self.assertIs(board, e.board)
        self.assertEqual(e.files.path, path)
        self.assertEqual(before, save_s3dx(e.board, e.styles))
        g.load(self.native)
        self.assertFalse(g.hidden)
        self.assertEqual(g.xyz, (0, 0, 0))

    def test_scan_and_space(self):
        e, g = self.e, self.g
        g.move(TOP, 90 + 15j)
        g.move(SIDE, 5j)
        self.assertIsNone(g.section(89))
        self.assertIsNone(g.section(g.board.length + 91))
        top = e.views[TOP]
        top.setFocus()
        QTest.mouseClick(top, Qt.LeftButton, Qt.ShiftModifier, top.screen(700).toPoint())
        self.assertIsNotNone(e.preview)
        with patch.object(g.board, "section_at", wraps=g.board.section_at) as section:
            e.scan(847)
            shown = {v: c.grab().toImage() for v, c in e.views.items()}
            section.assert_called_with(757)
        QTest.keyClick(top, Qt.Key_Space)
        self.assertFalse(g.visible)
        for v, c in e.views.items():
            self.assertNotEqual(c.grab().toImage(), shown[v])
            self.assertFalse(c.ghost_paths)
        QTest.keyClick(top, Qt.Key_Space)
        self.assertTrue(g.visible)
        self.assertEqual(e.preview.x, 847)

    def test_move_and_nudge(self):
        e, g = self.e, self.g
        before = e.files.state()
        for v in (TOP, SIDE):
            c = e.views[v]
            c.grab()
            self.assertFalse(
                c.ghost_hit(c.screen(800 + 0j)) if v == TOP else c.ghost_hit(c.screen(-100))
            )
            pos = next(
                p
                for i in range(12, 89)
                if (p := c.ghost_paths[0].pointAtPercent(i / 100).toPoint())
                and c.rect().contains(p)
                and c.ghost_hit(p)
                and not c.nearby(p)
            )
            start = g.xyz
            end = pos + QPoint(9, -4)
            delta = c.world(end) - c.world(pos)
            QTest.mousePress(c, Qt.LeftButton, pos=pos)
            QTest.mouseMove(c, end)
            QTest.mouseRelease(c, Qt.LeftButton, pos=end)
            self.assertEqual(g.selected, v)
            QTest.keyClick(c, Qt.Key_Right)
            QTest.keyClick(c, Qt.Key_Up, Qt.ShiftModifier)
            QTest.keyClick(c, Qt.Key_Left, Qt.ControlModifier)
            self.assertAlmostEqual(g.xyz[0], start[0] + delta.real + 0.9)
            axis = 1 if v == TOP else 2
            self.assertAlmostEqual(g.xyz[axis], start[axis] + delta.imag + 10)
            self.assertEqual(g.xyz[3 - axis], start[3 - axis])
            QTest.keyClick(c, Qt.Key_Escape)
            self.assertIsNone(g.selected)
        self.assertFalse(e.past)
        self.assertEqual(e.files.state(), before)

    def test_pitch_preview_commit_and_unload(self):
        e, g = self.e, self.g
        original = save_s3dx(g.board)
        state = e.files.state()
        g.move(TOP, 21 + 8j)
        g.move(SIDE, 4j)
        d = GhostDialog(g)
        d.show()
        self.app.processEvents()

        def images():
            return {v: c.grab().toImage() for v, c in e.views.items()}

        before = images()
        d.angle.stepUp()
        self.assertEqual(g.preview.degrees, 0.1)
        d.angle.setValue(2.34)
        live = images()
        self.assertEqual(live[TOP], before[TOP])
        self.assertEqual(live[SECTION], before[SECTION])
        self.assertNotEqual(live[SIDE], before[SIDE])
        d.accept()
        self.assertEqual(g.pitch.degrees, 2.34)
        after = images()
        self.assertEqual(live[SIDE], after[SIDE])
        for v in (TOP, SECTION):
            self.assertNotEqual(after[v], before[v])
        self.assertEqual(g.xyz, (21, 8, 4))
        d = GhostDialog(g)
        d.show()
        d.angle.setValue(-5)
        d.reject()
        self.assertIsNone(g.preview)
        self.assertEqual(images(), after)
        e.scan(824)
        self.assertTrue(g.section(824))
        e.views[SECTION].grab()
        e.stop_scan()
        self.assertEqual(original, save_s3dx(g.board))
        d = GhostDialog(g)
        d.show()
        d.unload_button.click()
        self.assertIsNone(g.board)
        self.assertIsNone(g.skin)
        self.assertIsNone(g.rows)
        self.assertFalse(e.ghost_tools.shortcut.isEnabled())
        self.assertFalse(g.visible)
        self.assertTrue(d.panel.isHidden())
        d.accept()
        self.assertEqual(state, e.files.state())
        self.assertFalse(e.past)

    def test_geometry_absolute_angles_and_plane_cuts(self):
        from math import cos, radians, sin

        from boardlab.model.bezier import value
        from boardlab.model.ghost_geometry import Pitch

        g = self.g
        for path in (self.native, self.plain):
            g.load(path)
            b = g.board
            length = b.length
            mid = length / 2
            z0 = value(b.curve(BASE, SIDE), mid)
            for angle in (2, 3, -4.27):
                g.preview_angle(angle)
                g.finish_angle(True)
                p = g.pitch
                self.assertEqual(p.side, Pitch(b, angle).side)
                self.assertEqual(p.rotate(complex(mid, z0)), complex(mid, z0))
                c, s = cos(radians(angle)), sin(radians(angle))
                self.assertIsNone(g.section(-500))
                self.assertIsNone(g.section(length + 500))
                for x in (5.5, length * 0.33, mid, length - 3.5):
                    for name in (BASE, APEX):
                        z = value(b.curve(name, SIDE), x)
                        y = 0 if name == BASE else value(b.curve(name, TOP), x)
                        rx = mid + (x - mid) * c - (z - z0) * s
                        rz = z0 + (x - mid) * s + (z - z0) * c
                        points = [v for segment in g.section(rx) for v in segment]
                        self.assertLess(min(abs(v - complex(y, rz)) for v in points), 0.04)
                for i in range(0, len(g.rows), 20):
                    x = g.rows[i][0]
                    projected = g.skin.top[APEX][i].p
                    z = value(b.curve(APEX, SIDE), x)
                    self.assertAlmostEqual(projected.real, mid + (x - mid) * c - (z - z0) * s)
                    self.assertAlmostEqual(projected.imag, value(b.curve(APEX, TOP), x))
            g.preview_angle(0)
            g.finish_angle(True)
            self.assertIsNone(g.skin)
            self.assertIs(g.pitch.side[BASE], b.curve(BASE, SIDE))
            self.assertEqual(g.section(mid).points[BASE].p, b.section_at(mid).points[BASE].p)

    def test_rotated_skin_between_named_curves(self):
        """Compare an interior rail point with the nearest plane-cut segment."""
        from boardlab.model.bezier import cubic

        g = self.g
        g.preview_angle(-4.27)
        g.finish_angle(True)
        for x in (1, 120, 833, g.board.length - 1):
            section = g.board.section_at(x)
            names = g.board.names
            for n, m in zip(names, names[1:]):
                a, b, c, d = cubic(section.points[n], section.points[m])
                v = (a + 3 * b + 3 * c + d) / 8
                r = g.pitch.rotate(complex(x, v.imag))
                target = complex(v.real, r.imag)

                def distance(start, end):
                    edge = end - start
                    t = ((target - start) / edge).real if edge else 0
                    return abs(target - start - edge * max(0, min(t, 1)))

                self.assertLess(min(distance(*line) for line in g.section(r.real)), 0.04)
        g.move(TOP, 30 + 10j)
        g.reset()
        self.assertEqual(g.xyz, (0, 0, 0))
        self.assertEqual(g.pitch.degrees, 0)
        self.assertIsNone(g.skin)
