"""The headless editor and model report and enforce the same point rules."""

from unittest import TestCase

from boardlab.application import BoardLabApplication
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, MODES, SECTION, SIDE, TOP
from boardlab.model.rules import POINT_RULES


class PointRuleTests(TestCase):
    def setUp(self):
        self.app = BoardLabApplication(initial_board=Board())

    def test_mode_rejections_match_the_query_without_changing_history(self):
        app = self.app
        cases = (
            ((TOP, APEX, 0), ("Angular", "Vertical")),
            ((SIDE, BASE, 2), ("Angular", "Horizontal")),
            ((SECTION, DECK, 2), ("Horizontal", "Angular")),
            ((SECTION, APEX, 2), ("Vertical",)),
            ((SIDE, "Rail", 0), ()),
        )
        for key, expected in cases:
            app.selection.select(key)
            rules = app.editing.point_rules()
            self.assertEqual(rules, app.document.board.point_rules(*key))
            self.assertIn(rules.rule, POINT_RULES)
            self.assertEqual(rules.modes, expected)
            self.assertTrue(rules.hint)
            for mode in MODES:
                with self.subTest(key=key, mode=mode):
                    if mode in expected:
                        self.assertIsNone(rules.reason(mode))
                        continue
                    with self.assertRaises(ValueError) as error:
                        app.editing.set_tangent_mode(mode)
                    self.assertEqual(str(error.exception), rules.reason(mode))
                    self.assertEqual(app.editing.point_rules(), rules)
                    self.assertFalse(app.documents.dirty)
                    self.assertFalse(app.history.past)

    def test_guide_ownership_and_missing_handles(self):
        app = self.app
        key = SIDE, APEX, 0
        app.selection.select((SECTION, APEX, 2))
        locked = app.editing.point_rules(key)
        for part in ("anchor", "incoming", "outgoing"):
            self.assertEqual(locked.locks(part), (True, True))
        apex = app.editing.point_rules()
        self.assertEqual(apex.locks("anchor"), (True, False))
        app.editing.toggle(APEX, SIDE, True)
        self.assertEqual(app.editing.point_rules().locks("anchor"), (True, True))
        self.assertEqual(app.editing.point_rules().locks("incoming"), (True, False))
        app.selection.select(key)
        app.editing.set_tangent_mode("Horizontal")
        rules = app.editing.point_rules()
        self.assertEqual(rules.modes, ("Angular", "Horizontal"))
        self.assertEqual(rules.locks("anchor"), (True, False))
        self.assertEqual(rules.locks("incoming"), (True, True))
        self.assertEqual(rules.locks("outgoing"), (False, True))
        self.assertEqual(locked.modes, ())
        with self.assertRaises(AttributeError):
            rules.mode = "Angular"

    def test_passive_slice_drag_requires_both_axes_free(self):
        for views in ((), (TOP,), (SIDE,), (TOP, SIDE)):
            with self.subTest(views=views):
                app = BoardLabApplication(initial_board=Board())
                key = SECTION, "Rail", 2
                app.selection.select(key)
                app.editing.set_tangent_mode("Passive")
                for view in views:
                    app.editing.toggle("Rail", view, True)
                app.selection.select(key)
                policy = app.editing.point_rules()
                self.assertEqual(policy.can_slide, not views)
                self.assertEqual(policy.anchor_locked, bool(views))
                b = app.document.board
                point = b.slices[2].points["Rail"]
                old = point.p
                app.history.begin_drag()
                app.editing.update_drag("anchor", old - 10)
                app.history.end_drag()
                self.assertEqual(point.p == old, bool(views))
                for view in (TOP, SIDE):
                    self.assertIn(b.samples("Rail", view)[2], [p.p for p in b.curve("Rail", view)])

    def test_passive_rules_follow_selection_through_undo_and_redo(self):
        app = self.app
        key = SECTION, "Rail", 2
        app.selection.select(key, "incoming")
        active = app.editing.point_rules()
        self.assertEqual(active.modes, MODES)
        self.assertEqual(active.locks("incoming"), (False, False))
        app.editing.set_tangent_mode("Passive")
        passive = app.editing.point_rules()
        self.assertEqual(passive.mode, "Passive")
        for part in ("anchor", "incoming", "outgoing"):
            self.assertEqual(passive.locks(part), (True, True))
        self.assertIsNone(passive.reason("Angular"))
        app.history.undo()
        self.assertEqual(app.selection.state.part, "incoming")
        self.assertEqual(app.editing.point_rules(), active)
        app.history.redo()
        self.assertEqual(app.selection.state.part, "anchor")
        self.assertEqual(app.editing.point_rules(), passive)
