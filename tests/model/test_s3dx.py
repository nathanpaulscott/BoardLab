from unittest import TestCase
from xml.etree import ElementTree as ET

from boardlab.io.s3dx import digest, load_s3dx, save_s3dx
from boardlab.io.shape3d import export_shape, load_shape
from boardlab.model.board import Board
from boardlab.model.entities import SECTION, TOP


class NativeFiles(TestCase):
    def test_mixed_legacy_ownership_freezes_entire_projection(self):
        root = ET.fromstring(save_s3dx(Board()))
        ext = root.find("BoardLab")
        model = ext.find("Model")
        for row in model.findall(".//Projection"):
            row.attrib.pop("auto")
        rail = model.find(".//LongitudinalCurve[@name='Rail']")
        rail.find("Projection[@view='Top']/Point[2]").set("auto", "0")
        ext.set("modelHash", digest(model))
        b, _, warning = load_s3dx(ET.tostring(root))
        self.assertIsNone(warning)
        self.assertFalse(b.projection("Rail", TOP).tangent_auto)
        self.assertTrue(b.projection("Deck 1", TOP).tangent_auto)
        raw = save_s3dx(b)
        row = ET.fromstring(raw).find(".//LongitudinalCurve[@name='Rail']/Projection[@view='Top']")
        self.assertEqual(row.get("auto"), "0")
        self.assertEqual({p.get("auto") for p in row.findall("Point")}, {"0"})
        self.assertEqual(load_s3dx(raw)[0].longitudinal, b.longitudinal)

    def test_deletion_flag_scope_and_validation(self):
        b = Board()
        with self.assertRaises(AttributeError):
            b.slices[1].points["Rail"].preserveOnSliceDeletion = True
        root = ET.fromstring(save_s3dx(b))
        ext = root.find("BoardLab")
        model = ext.find("Model")
        flag = "preserveOnSliceDeletion"
        self.assertFalse(model.findall(".//Point[@independent]"))
        for point in model.findall(".//Projection/Point"):
            self.assertIn(point.get(flag), ("0", "1"))
        self.assertFalse(model.findall(f".//Slice/Point[@{flag}]"))
        self.assertNotIn(flag.encode(), export_shape(b))
        for path, value in (
            (".//Slice/Point", "1"),
            (".//Projection/Point", "2"),
            (".//Projection/Point", None),
        ):
            point = model.find(path)
            original = point.attrib.copy()
            if value is None:
                del point.attrib[flag]
            else:
                point.set(flag, value)
            ext.set("modelHash", digest(model))
            self.assertTrue(load_s3dx(ET.tostring(root))[2])
            point.attrib = original

    def test_plain_between_slice_knots_survive_rebuild_and_deletion(self):
        from boardlab.model.bezier import split_at_x
        from boardlab.model.entities import SIDE

        source = Board()
        for view in (TOP, SIDE):
            split_at_x(source.curve("Rail", view), 944)
        source.set_projection_editable("Rail", TOP, True)
        raw = export_shape(source)
        b, styles, warning = load_s3dx(raw)
        self.assertIsNone(styles)
        self.assertIsNone(warning)
        for view in (TOP, SIDE):
            self.assertEqual(
                [pt.p.real for pt in b.curve("Rail", view) if pt.preserveOnSliceDeletion], [944]
            )
        self.assertEqual(export_shape(b), raw)
        b.set_projection_editable("Rail", TOP, False)
        for view in (TOP, SIDE):
            b.refresh_locked("Rail", view)
        index = b.insert_slice(944)
        b, _, warning = load_s3dx(save_s3dx(b))
        self.assertIsNone(warning)
        b.remove_slice(index)
        aligned = b.slices[1].x
        b.remove_slice(1)
        for view in (TOP, SIDE):
            knots = {p.p.real: p for p in b.curve("Rail", view)}
            self.assertTrue(knots[944].preserveOnSliceDeletion)
            self.assertNotIn(aligned, knots)

    def test_native_policy_overrides_plain_inference(self):
        b = Board()
        x = b.slices[1].x
        b.curve("Rail", TOP)[1].preserveOnSliceDeletion = True
        raw = save_s3dx(b)
        native, _, warning = load_s3dx(raw)
        self.assertIsNone(warning)
        plain = load_s3dx(raw, standard_only=True)[0]
        for board in (native, plain):
            board.remove_slice(1)
        self.assertIn(x, [p.p.real for p in native.curve("Rail", TOP)])
        self.assertNotIn(x, [p.p.real for p in plain.curve("Rail", TOP)])

    def test_exact_model_and_clean_copy(self):
        b = Board()
        b.set_projection_editable("Rail", TOP, True)
        b.set_tangent_auto(TOP, "Rail", False)
        b.set_projection_editable("Rail", TOP, False)
        b.insert_longitudinal_curve("Deck 1", "D & B")
        style = {"Rail": {"color": "#abcdef", "width": 1.25}}
        data = save_s3dx(b, style)
        c, styles, warning = load_s3dx(data)
        self.assertIsNone(warning)
        self.assertEqual(styles, style)
        self.assertEqual(c.longitudinal, b.longitudinal)
        self.assertEqual(c.slices, b.slices)
        self.assertEqual(len(ET.fromstring(save_s3dx(c, styles)).findall(".//BoardLab")), 1)
        self.assertIsNone(ET.fromstring(export_shape(c)).find("BoardLab"))
        self.assertEqual(load_shape(data).names, b.names)
        self.assertIsNone(load_s3dx(data, True)[1])

    def test_incomplete_snapshot_uses_standard_geometry(self):
        root = ET.fromstring(save_s3dx(Board()))
        extension = root.find("BoardLab")
        model = extension.find("Model")
        model.remove(model.find("FinBoxes"))
        extension.set("modelHash", digest(model))
        raw = ET.tostring(root)
        board, styles, warning = load_s3dx(raw)
        self.assertIn("Using standard Shape3D", warning)
        self.assertIsNone(styles)
        self.assertEqual(board.slices, load_shape(raw).slices)
        self.assertIsNone(load_s3dx(save_s3dx(board))[2])

    def test_external_edit(self):
        root = ET.fromstring(save_s3dx(Board()))
        point = root.find("Board/Couples_2/Bezier3d/Control_points/Polygone3d/Point3d[2]/z")
        point.text = "1.25"
        board, styles, message = load_s3dx(ET.tostring(root))
        self.assertIsNotNone(message)
        self.assertIsNone(styles)
        self.assertEqual(board.slices[2].points["Rail"].p.imag, 12.5)

    def test_plain_and_damaged(self):
        raw = export_shape(Board())
        self.assertEqual(load_s3dx(raw)[1:], (None, None))
        root = ET.fromstring(save_s3dx(Board()))
        root.find("BoardLab/Model").clear()
        self.assertTrue(load_s3dx(ET.tostring(root))[2])
        with self.assertRaisesRegex(ValueError, "Encrypted"):
            load_s3dx(b"<Shape3d_design><Board/></Shape3d_design>")

    def test_scene_and_size(self):
        root = ET.fromstring(export_shape(Board()))
        ET.SubElement(root, "Scene", test="keep")
        b = load_shape(ET.tostring(root))
        raw = save_s3dx(b)
        self.assertEqual(ET.fromstring(raw).find("Scene").get("test"), "keep")
        c = load_s3dx(raw)[0]
        self.assertEqual(save_s3dx(c), raw)

    def test_calculated_projection_controls(self):
        from boardlab.model.bezier import split_at_x
        from boardlab.model.entities import SIDE

        source = Board()
        for view in (TOP, SIDE):
            split_at_x(source.curve("Rail", view), 944.0)
        raw = export_shape(source)
        b = load_shape(raw)
        expected = sorted([s.x for s in b.slices] + [944.0])
        old = b.section_at(944)
        for view in (TOP, SIDE):
            original = b.curve("Rail", view)
            for enabled in (False, True, False):
                b.set_projection_editable("Rail", view, enabled)
                self.assertEqual([pt.p.real for pt in b.curve("Rail", view)], expected)
                self.assertIs(b.curve("Rail", view), original)
                self.assertEqual(old, b.section_at(944))
        self.assertEqual(export_shape(b), raw)
        b.set_projection_editable("Rail", TOP, True)
        c, _, warning = load_s3dx(save_s3dx(b))
        self.assertIsNone(warning)
        self.assertEqual(c.longitudinal, b.longitudinal)
        c.change((TOP, "Rail", 2), "anchor", 944 + 209j)
        self.assertEqual(c.curve("Rail", TOP)[2].p, 944 + 209j)
        self.assertEqual(c.curve("Rail", SIDE), b.curve("Rail", SIDE))
        self.assertEqual(load_s3dx(save_s3dx(c))[0].longitudinal, c.longitudinal)

    def test_real_independent_guide_survives(self):
        b = Board()
        b.set_projection_editable("Rail", TOP, True)
        b.insert_projection_knot("Rail", TOP, 944)
        c = load_shape(export_shape(b))
        self.assertIn(944, [p.p.real for p in c.curve("Rail", TOP)])
        b.set_projection_editable("Rail", TOP, False)
        c, _, warning = load_s3dx(save_s3dx(b))
        self.assertIsNone(warning)
        self.assertIn(944, [p.p.real for p in c.curve("Rail", TOP)])

    def test_native_structure(self):
        root = ET.fromstring(save_s3dx(Board()))
        self.assertEqual(root.find("BoardLab").get("schema"), "3")
        model = root.find("BoardLab/Model")
        curves = model.findall("LongitudinalCurves/LongitudinalCurve")
        self.assertEqual(len(curves), 5)
        self.assertEqual(len(model.findall(".//Projection")), 8)
        for curve in curves:
            expected = {"Side"} if curve.get("name").startswith("Stringer") else {"Top", "Side"}
            self.assertEqual({p.get("view") for p in curve}, expected)
            for p in curve:
                self.assertIn(p.get("editable"), ("true", "false"))
                self.assertNotIn("kind", p.attrib)
        for tag in ("Families", "Family", "Curve"):
            self.assertIsNone(model.find(".//" + tag))

    def test_unsupported_snapshot_recovers_only_standard_board(self):
        root = ET.fromstring(save_s3dx(Board()))
        root.find("BoardLab").set("schema", "2")
        board, styles, warning = load_s3dx(ET.tostring(root))
        self.assertTrue(warning)
        self.assertIsNone(styles)
        self.assertEqual(board.names, Board().names)

    def test_imported_angle_and_manual_handle_survive(self):
        from boardlab.model.bezier import split_at_x

        b = Board()
        split_at_x(b.curve("Rail", TOP), 944)
        b = load_shape(export_shape(b))
        key = (TOP, "Rail", 2)
        b.set_projection_editable("Rail", TOP, True)
        b.change(key, "mode", "Angular")
        b.change(key, "incoming", 920 + 193j)
        from copy import deepcopy

        original = deepcopy(b.curve("Rail", TOP))
        b.set_projection_editable("Rail", TOP, False)
        with self.assertRaises(ValueError):
            b.change(key, "anchor", 945 + 205j)
        b = load_s3dx(save_s3dx(b))[0]
        self.assertEqual(b.curve("Rail", TOP), original)
        b.change((SECTION, "Rail", 1), "anchor", 190 + 5j)
        b.set_projection_editable("Rail", TOP, True)
        self.assertEqual(b.curve("Rail", TOP)[2], original[2])


class StandardGeometry(TestCase):
    omitted = {"Otl", "StrDeck", "StrBot", "SliceTail", "SliceCenter", "SliceNose", "ProfilTopDef"}

    def check_output(self, raw):
        board = ET.fromstring(raw).find("Board")
        self.assertFalse(self.omitted.intersection(child.tag for child in board))
        for tag in ("curveDefTop2", "curveDefSide0", "curveDefSide4", "Couples_0"):
            self.assertIsNotNone(board.find(tag))
        reopened, _, warning = load_s3dx(raw)
        self.assertIsNone(warning)
        self.assertEqual(reopened.names, Board().names)

    def test_save_export_and_reopen(self):
        root = ET.fromstring(export_shape(Board()))
        self.check_output(ET.tostring(root))
        board = root.find("Board")
        # Empty duplicate curves must not override valid indexed definitions.
        for tag in self.omitted:
            ET.SubElement(board, tag)
        source = load_shape(ET.tostring(root))
        for writer in (export_shape, save_s3dx):
            self.check_output(writer(source))
            self.check_output(writer(source, along_stringer=True))
        source.insert_slice(727)
        for writer in (export_shape, save_s3dx):
            data = writer(source)
            self.check_output(data)
            self.assertEqual(load_s3dx(data, True)[0].slices[2].x, 727)

    def test_missing_definition_is_rebuilt_from_original(self):
        root = ET.fromstring(export_shape(Board()))
        node = root.find("Board")
        for tag, alternate in (
            ("Otl", "curveDefTop2"),
            ("StrBot", "curveDefSide0"),
            ("StrDeck", "curveDefSide4"),
        ):
            curve = node.find(alternate)
            ET.SubElement(node, tag).append(curve.find("BezierDef/Bezier3d"))
            node.remove(curve)
        self.check_output(export_shape(load_shape(ET.tostring(root))))
