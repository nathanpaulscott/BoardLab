"""Shape3D passive points, including multiple knots on one parent."""

from copy import deepcopy
from unittest import TestCase
from xml.etree import ElementTree as ET

from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.io.shape3d import read_curve, write_curve
from boardlab.model.bezier import Point, activate_knot, cubic, rebuild_run, value
from boardlab.model.board import Board
from boardlab.model.entities import APEX, SECTION, TOP
from boardlab.model.fitting import joined_handles


class PassiveTests(TestCase):
    def test_known_parent(self):
        # A planar parent with a halfway subdivision. File coordinates are cm.
        c = ET.Element("Otl")
        curve = ET.SubElement(c, "Bezier3d")
        ET.SubElement(curve, "Degree").text = "3"
        for name, coords in {
            "Control_points": [(0, 0), (5, 3), (10, 0)],
            "Tangents_1": [(0, 0), (3, 3), (9, 2)],
            "Tangents_2": [(1, 2), (7, 3), (10, 0)],
            "Tangents_1_Passifs": [(0, 0), (3, 3), (8, 4)],
            "Tangents_2_Passifs": [(2, 4), (7, 3), (10, 0)],
        }.items():
            poly = ET.SubElement(ET.SubElement(curve, name), "Polygone3d")
            for j, (x, y) in enumerate(coords):
                node = ET.SubElement(poly, "Point3d")
                for k, v in zip("xyz", (x, y, 0)):
                    ET.SubElement(node, k).text = str(v)
                if name == "Control_points" and j == 1:
                    ET.SubElement(node, "u").text = "0.5"
        for j, code in enumerate((64, 128, 2)):
            ET.SubElement(curve, f"Tangent_type_point_{j}").text = str(code)
        a, p, b = read_curve(c, TOP)
        self.assertEqual([a.mode, p.mode, b.mode], ["Fixed angle", "Passive", "Continuous"])
        self.assertEqual((p.incoming, p.outgoing), (None, None))
        self.assertEqual((a.at("outgoing"), b.at("incoming")), (20 + 40j, 80 + 40j))
        self.assertEqual(cubic(a, p), (0, 10 + 20j, 30 + 30j, 50 + 30j))
        self.assertEqual(cubic(p, b), (50 + 30j, 70 + 30j, 90 + 20j, 100))

    def test_parent_edit_and_file_round_trip(self):
        board = Board()
        pts = board.curve(APEX, TOP)
        original = deepcopy(pts)
        i = board.insert_projection_knot(APEX, TOP, 402)
        key = TOP, APEX, i
        board.change(key, "mode", "Passive")
        for x in range(0, 1951, 5):
            self.assertAlmostEqual(value(pts, x), value(original, x), 8)
        old = deepcopy(pts)
        board.change(key, "anchor", 500 + 20j)
        self.assertEqual(pts, old)
        board.change((TOP, APEX, i + 1), "incoming", pts[i + 1].at("incoming") - 35)
        self.assertNotEqual(pts[i].p, old[i].p)
        self.assertEqual(pts[i].passive_u, old[i].passive_u)
        data = save_s3dx(board)
        for standard in (True, False):
            result, _, warning = load_s3dx(data, standard)
            self.assertIsNone(warning)
            other = result.curve(APEX, TOP)
            self.assertEqual(other[i].mode, "Passive")
            self.assertAlmostEqual(other[i + 1].incoming, pts[i + 1].incoming)
            for x in range(0, 1951, 25):
                self.assertAlmostEqual(value(pts, x), value(other, x), 6)
        board.change(key, "mode", "Continuous")
        self.assertIsNotNone(pts[i].at("incoming"))

    def test_consecutive_reversed_section(self):
        chain = (
            [Point(0j, outgoing=9 + 6j)]
            + [Point(0j, mode="Passive", passive_u=u) for u in (0.2, 0.4, 0.7)]
            + [Point(20 + 1j, incoming=-2 + 7j)]
        )
        rebuild_run(chain, 0, 4)
        node = ET.Element("Couples_0")
        write_curve(node, chain, SECTION, station=0)
        self.assertAlmostEqual(float(node.findtext("Bezier3d/Control_points/*/Point3d[2]/u")), 0.3)
        other = read_curve(node, SECTION)
        for a, b in zip(chain, other):
            self.assertAlmostEqual(a.passive_u, b.passive_u)
            self.assertAlmostEqual(a.p, b.p)
        before = [cubic(a, b) for a, b in zip(other, other[1:])]
        activate_knot(other, 2)
        self.assertEqual(other[1].mode, "Passive")
        self.assertEqual(other[3].mode, "Passive")
        self.assertEqual(before, [cubic(a, b) for a, b in zip(other, other[1:])])

    def test_remove_passive_preserves_parent(self):
        board = Board()
        points = board.curve(APEX, TOP)
        old = deepcopy(points)
        i = board.insert_projection_knot(APEX, TOP, 652)
        board.change((TOP, APEX, i), "mode", "Passive")
        board.remove_projection_knot(APEX, TOP, i)
        for x in range(0, 1951, 25):
            self.assertAlmostEqual(value(old, x), value(points, x), 8)

    def test_real_anchor_becomes_derived(self):
        board = Board()
        pts = board.curve(APEX, TOP)
        original = deepcopy(pts)
        unchanged = [original[0], original[-1]]
        parent = deepcopy(unchanged)
        parent[0].outgoing, parent[-1].incoming = joined_handles(*original, plan=True)
        board.change((TOP, APEX, 1), "mode", "Passive")
        self.assertEqual(pts[1].mode, "Passive")
        self.assertEqual(pts[1].p.real, original[1].p.real)
        for x in range(0, 1951, 20):
            self.assertAlmostEqual(value(pts, x), value(parent, x), 8)

        def error(curve):
            return sum((value(curve, x) - value(original, x)) ** 2 for x in range(0, 1951, 20))

        self.assertLess(error(pts), error(unchanged))
        with self.assertRaises(ValueError):
            board.change((TOP, APEX, 0), "mode", "Passive")
