from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from boardlab.application import BoardLabApplication
from boardlab.io.guide_points import pairs_text, parse_pairs
from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.io.shape3d import export_shape
from boardlab.model.entities import BASE, DECK, SIDE, TOP
from boardlab.model.guides import LOWER, UPPER
from boardlab.units import Units


class Measurements(TestCase):
    def test_csv_units_and_validation(self):
        pts = (10 + 20j, 30 - 40j)
        for raw in ("(1,2), (3,-4)", "X\tZ\n1\t2\n3\t-4", "1;2\n3;-4"):
            self.assertEqual(parse_pairs(raw, SIDE, Units(1)), pts)
        self.assertEqual(parse_pairs(pairs_text(pts, Units(1)), SIDE, Units(1)), pts)
        self.assertEqual(parse_pairs("1 1/2,2", TOP, Units(3))[0].imag, 50.8)
        for raw in ("", "1,2,3", "1,2\n2,nan", "1,2\nhello,3", "x,y\n1,2"):
            with self.assertRaises(ValueError):
                parse_pairs(raw, SIDE, Units())

    def test_persistence_scale_and_export(self):
        app = BoardLabApplication()
        b = app.document.board
        self.assertNotIn(b"GuidePoints", save_s3dx(b))
        plain = export_shape(b)
        sets = {key: (1j * i, 10 + 2j * i) for i, key in enumerate([SIDE, TOP, UPPER, LOWER])}
        for key, points in sets.items():
            app.guides.replace(key, points)
        self.assertTrue(app.documents.dirty)
        self.assertEqual(plain, export_shape(b))
        scaled = b.scaled(1.2)
        self.assertEqual(
            {**scaled.guides, **scaled.slices[app.selection.state.station].guides}, sets
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "guides.s3dx"
            app.documents.save_as(path)
            self.assertFalse(app.documents.dirty)
            self.assertFalse(load_s3dx(path.read_bytes(), standard_only=True)[0].guides)
            app.documents.open(path)
            self.assertEqual(app.guides.visible_sets(), sets)
            self.assertFalse(app.guides.past)
            self.assertNotIn(b"GuidePoints", export_shape(app.document.board))
            app.guides.replace(TOP, ())
            self.assertTrue(app.documents.dirty)
            app.guides.travel()
            self.assertFalse(app.documents.dirty)

    def test_native_stringer_series_and_legacy_side(self):
        app = BoardLabApplication()
        g, b = app.guides, app.document.board
        bottom = (50j, 900 + 4j)
        top = (80j, 900 + 69j)
        g.replace(SIDE, bottom)
        legacy = save_s3dx(b)
        g.select_target(SIDE, DECK)
        g.replace(SIDE, top)
        data = save_s3dx(b)
        for raw, expected in ((legacy, ()), (data, top)):
            loaded, styles, warning = load_s3dx(raw)
            self.assertIsNone(warning)
            self.assertEqual(save_s3dx(loaded, styles), raw)
            restored = BoardLabApplication(initial_board=loaded).guides
            self.assertEqual(restored.points(SIDE), bottom)
            restored.select_target(SIDE, DECK)
            self.assertEqual(restored.points(SIDE), expected)
            self.assertFalse(load_s3dx(raw, standard_only=True)[0].guides)
        g.select_target(SIDE, BASE)
        self.assertEqual(g.points(SIDE), bottom)

    def test_guide_and_board_history(self):
        a = BoardLabApplication()
        g = a.guides
        g.replace(SIDE, (1j, 3j))
        a.editing.scale_board(1.1)
        g.begin(SIDE, 0)
        for i in range(100):
            g.move(complex(i, 4))
        g.finish()
        self.assertEqual(len(g.past), 2)
        a.history.undo()
        self.assertEqual(g.points(SIDE), (99 + 4j, 3j))
        g.travel()
        self.assertEqual(g.points(SIDE), (1j, 3j))
        a.history.redo()
        self.assertEqual(g.points(SIDE), (1j, 3j))
        g.travel(True)
        g.begin(SIDE, 1)
        g.move(5j)
        g.finish(True)
        self.assertEqual(g.points(SIDE), (99 + 4j, 3j))

    def test_native_multi_slice_and_plain_export(self):
        a = BoardLabApplication()
        b = a.document.board
        plain = export_shape(b)
        for i in (1, 3):
            a.selection.station(i)
            a.guides.replace(UPPER, (10 + i * 1j,))
            a.guides.replace(LOWER, (20 - i * 1j,))
        data = save_s3dx(b)
        loaded, _, warning = load_s3dx(data)
        self.assertFalse(warning)
        self.assertEqual([s.guides for s in loaded.slices], [s.guides for s in b.slices])
        self.assertFalse(loaded.slices[2].guides)
        self.assertEqual(export_shape(b), plain)
        self.assertFalse(any(s.guides for s in load_s3dx(data, standard_only=True)[0].slices))
