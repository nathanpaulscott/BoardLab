"""Independent checks for v0.51 topology, units, persistence and constraints."""

import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from boardlab.io.s3dx import digest, load_s3dx, save_s3dx
from boardlab.io.shape3d import export_shape
from boardlab.model.bezier import BezierCurve, Point2D
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP


class EngineTests(unittest.TestCase):
    def test_projections(self):
        b = Board()
        for name in (DECK, BASE):
            self.assertEqual(set(b.longitudinal[name].projections), {SIDE})
            self.assertIsNone(b.projection(name, TOP))
            self.assertTrue(all(s.points[name].position.x == 0 for s in b.slices))
            self.assertIsNone(b.projection(name, TOP))
        for name in ("Deck 1", APEX, "Rail"):
            self.assertEqual(set(b.longitudinal[name].projections), {TOP, SIDE})
        self.assertIsInstance(b.slices[1].curve, BezierCurve)

    def test_coordinate_ownership(self):
        b = Board()
        rail = b.longitudinal["Rail"]
        b.set_projection_editable("Rail", TOP, True)
        p = b.slices[2].point_for(rail.id)
        start = p.position
        b.move_control_point(rail.id, SECTION, 2, Point2D(start.x + 20, start.y + 2))
        self.assertEqual(p.position, Point2D(start.x, start.y + 2))
        self.assertEqual(b.projection("Rail", SIDE).curve.sample_x(b.slices[2].x).y, p.position.y)

    def test_id_survives_rename_and_reordering(self):
        b = Board()
        b.insert_longitudinal_curve("Deck 1", "Edge")
        key = b.longitudinal["Edge"].id
        points = [s.point_for(key) for s in b.slices]
        b.insert_longitudinal_curve(DECK, "Extra")
        b.rename_curve(key, "Shoulder")
        b.remove_longitudinal_curve("Extra")
        for s, p in zip(b.slices, points):
            self.assertIs(p, s.points["Shoulder"])
            self.assertIs(p, s.point_for(key))
        c, _, warning = load_s3dx(save_s3dx(b))
        self.assertIsNone(warning)
        self.assertEqual(c.by_id(key).name, "Shoulder")
        self.assertEqual([s.point_for(key) for s in c.slices], points)
        self.assertNotIn(b"curveId=", export_shape(c))

    def test_startup_board_snapshot(self):
        data = (Path(__file__).resolve().parents[2] / "examples" / "NFB-v4.s3dx").read_bytes()
        b, styles, warning = load_s3dx(data)
        self.assertIsNone(warning)
        styles = {"Rail": {"width": 2.5}}
        c, restored, warning = load_s3dx(save_s3dx(b, styles))
        self.assertEqual(restored, styles)
        self.assertIsNone(warning)
        self.assertEqual(c.longitudinal, b.longitudinal)

    def test_snapshot_association(self):
        b = Board()
        root = ET.fromstring(save_s3dx(b))
        ext = root.find("BoardLab")
        model = ext.find("Model")
        row = model.find("Slices/Slice")
        row[:] = list(reversed(row[:]))
        ext.set("modelHash", digest(model))
        c, _, warning = load_s3dx(ET.tostring(root))
        self.assertIsNone(warning)
        self.assertEqual(c.slices, b.slices)
        row[0].set("curveId", row[1].get("curveId"))
        ext.set("modelHash", digest(model))
        self.assertIsNotNone(load_s3dx(ET.tostring(root))[2])

    def test_subdivision_preserves_curve(self):
        b = Board()
        curve = b.projection(APEX, TOP).curve
        values = [curve.sample_x(x) for x in range(0, 1951, 5)]
        b.insert_projection_knot(APEX, TOP, 647.5)
        for p in values:
            self.assertAlmostEqual(p.y, curve.sample_x(p.x).y, 8)
