from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from boardlab.application import BoardLabApplication
from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.io.shape3d import export_shape, load_shape
from boardlab.model.bezier import value
from boardlab.model.entities import APEX, BASE, SECTION, SIDE, TOP
from boardlab.model.geometry import section_extents
from boardlab.model.longitudinal.registry import calculate
from tests.fixtures import LEGACY_BOARD


class InterpolationTests(TestCase):
    def setUp(self):
        template = patch("boardlab.controllers.document.DEFAULT_BOARD", LEGACY_BOARD)
        template.start()
        self.addCleanup(template.stop)
        self.app = BoardLabApplication()
        self.b = self.app.document.board

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_recalculate_leaves_opened_and_saved_outlines_fixed(self):
        a = self.app
        x = (self.b.slices[1].x + self.b.slices[2].x) / 2
        with TemporaryDirectory() as folder:
            for method in ("solver", "blending"):
                with self.subTest(method=method):
                    original = deepcopy(self.b.longitudinal)
                    section = self.b.section_at(x).curve
                    a.interpolation.select(method)
                    self.assertNotEqual(self.b.longitudinal, original)
                    self.assertNotEqual(self.b.section_at(x).curve, section)
                    self.assertEqual(a.document.reference.longitudinal, original)
                    self.assertEqual(a.document.reference.section_at(x).curve, section)
                    a.documents.save_as(Path(folder) / "board.s3dx")
                    self.assertEqual(a.document.reference.longitudinal, self.b.longitudinal)

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_manual_curve_stays_frozen_until_reset(self):
        self.app.editing.auto_tangents(SIDE, "Rail", automatic=False)
        frozen = deepcopy(self.b.curve("Rail", SIDE))
        self.app.interpolation.select("solver")
        self.assertEqual(frozen, self.b.curve("Rail", SIDE))
        self.app.editing.auto_tangents(SIDE, "Rail")
        reset = deepcopy(self.b.curve("Rail", SIDE))
        self.assertTrue(self.b.projection("Rail", SIDE).tangent_auto)
        self.assertNotEqual(reset[1].outgoing, frozen[1].outgoing)
        self.app.interpolation.select("solver")
        self.assertEqual(reset, self.b.curve("Rail", SIDE))

    def test_supplied_corners_survive_rebuild(self):
        for name in (APEX, "Deck 1"):
            curve = self.b.curve(name, SIDE)
            corner = next(p for p in curve[1:-1] if p.mode == "Angular")
            self.b.refresh_locked(name, SIDE)
            self.assertIn(corner, self.b.curve(name, SIDE))

    def test_supplied_rail_preserves_handles_after_slice_move(self):
        # A curve supplied by a plain file remains manual, even with Edit off.
        b = load_shape(export_shape(self.b.scaled(1.05)))
        app = BoardLabApplication(initial_board=b)
        self.assertFalse(b.projection("Rail", TOP).tangent_auto)
        before = deepcopy(b.curve("Rail", TOP))
        key = (SECTION, "Rail", 4)
        app.editing.move_control_point(key, "anchor", b.slices[4].points["Rail"].p - 0.01)
        app.interpolation.select("original")
        before[4].p -= 0.01j
        self.assertEqual(b.curve("Rail", TOP), before)

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_explicit_reset_uses_selected_fit_in_either_edit_state(self):
        a = self.app
        a.interpolation.select("solver")
        expected = deepcopy(self.b.curve("Rail", TOP))
        for on in (False, True):
            a.editing.toggle("Rail", TOP, on)
            a.editing.auto_tangents(TOP, "Rail", False)
            a.editing.auto_tangents(TOP, "Rail", True)
            self.assertEqual(self.b.curve("Rail", TOP), expected)
            self.assertLess(value(expected, 110), value(self.b.curve(APEX, TOP), 110))

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_recalculate_reconciles_removed_station_and_allows_save(self):
        a = self.app
        a.interpolation.select("solver")
        a.editing.toggle("Rail", TOP, True)
        a.editing.remove_anchor((TOP, "Rail", 2))
        a.selection.select((TOP, "Rail", 2))
        selected = self.b.curve("Rail", TOP)[2].p
        a.editing.toggle("Rail", TOP, False)
        slices = deepcopy(self.b.slices)
        a.interpolation.select("solver")
        self.assertEqual(a.workspace.selection.key, (TOP, "Rail", 3))
        self.assertEqual(selected, self.b.curve("Rail", TOP)[3].p)
        self.assertEqual(slices, self.b.slices)
        for s in slices:
            self.assertAlmostEqual(value(self.b.curve("Rail", TOP), s.x), s.points["Rail"].p.real)
        a.editing.toggle("Rail", TOP, True)
        self.assertIsNone(load_s3dx(save_s3dx(self.b))[2])

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_ghost_and_working_import_match(self):
        a = self.app
        a.interpolation.select("solver")
        report = a.interpolation.summary
        a.ghost.load(LEGACY_BOARD)
        self.assertEqual(a.interpolation.summary, report)
        for name, feature in self.b.longitudinal.items():
            self.assertEqual(a.ghost.board.longitudinal[name].projections, feature.projections)

    def test_transaction_preserves_local_slice_deletion_fit(self):
        direct = deepcopy(self.b)
        direct.remove_slice(2)
        self.app.editing.remove_slice_at(2)
        self.assertEqual(self.b.longitudinal, direct.longitudinal)
        self.app.history.undo()
        self.assertEqual(len(self.app.document.board.slices), 7)

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_tail_slice_deletion_respects_outline_and_adjacent_spans(self):
        self.app.interpolation.select("solver")
        for index in (1, 2):
            with self.subTest(index=index):
                b = self.app.document.board
                before = deepcopy(b.curve("Rail", TOP))
                self.app.editing.remove_slice_at(index)
                rail = b.curve("Rail", TOP)
                self.assertEqual(rail[index].outgoing, before[index + 1].outgoing)
                self.assertEqual(rail[index - 1].incoming, before[index - 1].incoming)
                self.assertEqual(rail[index + 1 :], before[index + 2 :])
                for x in (0.1, 0.25, 1, *range(2, 380)):
                    section = b.section_at(x)
                    apex = section.points[APEX].p.real
                    self.assertLessEqual(section.points["Rail"].p.real, apex)
                    self.assertLessEqual(section_extents(section).half_width, apex + 0.01)
                self.app.history.undo()

    def test_original_is_proportional_even_without_scipy(self):
        with patch.dict("sys.modules", {"scipy.interpolate": None}):
            app = BoardLabApplication(interpolation="original")
        self.assertIn("used proportional slopes only", app.interpolation.summary)
        b = app.document.board
        for x, sign in ((93, 1), (94, -1)):
            gap = value(b.curve("Rail", SIDE), x) - value(b.curve(BASE, SIDE), x)
            self.assertGreater(sign * gap, 0)

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_plan_drag_previews_proportional_fit_before_solver(self):
        app = self.app
        app.interpolation.select("solver")
        app.workspace.selection.key = (SECTION, "Rail", 2)
        app.history.begin_drag()
        app.editing.update_drag("anchor", self.b.slices[2].points["Rail"].p - 1)
        live = self.b.curve("Rail", TOP)
        self.assertEqual(live, calculate(self.b, "Rail", TOP, "original", preview=True))
        self.assertLess(value(live, 110), value(self.b.curve(APEX, TOP), 110))
        app.history.cancel_drag()

    def test_unavailable_method_falls_back_without_moving_points(self):
        before = deepcopy(self.b.longitudinal)
        with patch.dict("sys.modules", {"boardlab.model.longitudinal.solver": None}):
            self.app.interpolation.select("solver")
        self.assertIn("used Original", self.app.interpolation.summary)
        self.assertEqual(before, self.b.longitudinal)
        self.assertFalse(self.app.history.past)

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_nfb_variants(self):
        original = deepcopy(self.b.longitudinal)
        slices = deepcopy(self.b.slices)
        inferred = {
            (n, v) for n, f in original.items() for v, p in f.projections.items() if p.tangent_auto
        }
        self.assertEqual(
            inferred,
            {("Rail", TOP), ("Deck 1", TOP), ("Rail", SIDE), ("Bot 1", SIDE), ("Bot 2", SIDE)},
        )
        for method in ("original", "blending", "solver"):
            with self.subTest(method=method):
                self.app.interpolation.select(method)
                self.assertNotIn("used Original", self.app.interpolation.summary)
                self.assertEqual(slices, self.b.slices)
                for name, feature in original.items():
                    for view, projection in feature.projections.items():
                        curve = self.b.curve(name, view)
                        self.assertEqual([p.p for p in projection.curve], [p.p for p in curve])
                        if not projection.tangent_auto:
                            self.assertEqual(projection.curve, curve)
                for i in range(101):
                    x = slices[1].x + (slices[2].x - slices[1].x) * i / 100
                    section = self.b.section_at(x)
                    width = section_extents(section).half_width
                    self.assertLessEqual(width, section.points[APEX].p.real + 1e-6)
                if method == "solver":
                    # Straight X. The measured Rail crosses below the bottom near 82 mm.
                    for x, sign in ((76, 1), (88, -1)):
                        bottom = value(self.b.curve(BASE, SIDE), x)
                        gap = value(self.b.curve("Rail", SIDE), x) - bottom
                        self.assertGreater(sign * gap, 0)
        for name, view in inferred:
            self.b.curve(name, view)[:] = calculate(self.b, name, view, "original")
        self.assertEqual(original, self.b.longitudinal)

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_drag_only_fits_on_release_and_undo_restores_handles(self):
        app = self.app
        app.interpolation.select("solver")
        before = deepcopy(self.b.longitudinal)
        app.workspace.selection.key = (SECTION, "Rail", 2)
        point = self.b.slices[2].points["Rail"].p
        with patch.object(app.interpolation, "run", wraps=app.interpolation.run) as run:
            app.history.begin_drag()
            app.editing.update_drag("anchor", point - 1j)
            app.editing.update_drag("anchor", point - 2j)
            self.assertEqual(
                self.b.curve("Rail", SIDE), calculate(self.b, "Rail", SIDE, "original")
            )
            run.assert_not_called()
            app.history.end_drag()
            run.assert_called_once()
        after = deepcopy(self.b.longitudinal)
        self.assertNotEqual(before, after)
        app.history.undo()
        self.assertEqual(before, app.document.board.longitudinal)
        app.history.redo()
        self.assertEqual(after, app.document.board.longitudinal)

    @skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
    def test_manual_editable_and_round_trip(self):
        self.app.editing.toggle("Rail", TOP, True)
        plan = deepcopy(self.b.curve("Rail", TOP))
        point = self.b.curve("Rail", SIDE)[1]
        self.app.editing.auto_tangents(SIDE, "Rail", False)
        point.outgoing *= 0.7
        manual = deepcopy(point)
        self.app.interpolation.select("solver")
        self.assertEqual(plan, self.b.curve("Rail", TOP))
        self.assertEqual(manual, self.b.curve("Rail", SIDE)[1])
        raw = save_s3dx(self.b)
        restored, _, warning = load_s3dx(raw)
        self.assertIsNone(warning)
        self.assertEqual(restored.longitudinal, self.b.longitudinal)
        self.assertEqual(save_s3dx(restored), raw)
        plain = load_shape(export_shape(restored))
        app = BoardLabApplication(initial_board=plain)
        before = deepcopy(plain.longitudinal)
        app.interpolation.select("blending")
        self.assertEqual(before, plain.longitudinal)
        self.assertFalse(app.history.past)
