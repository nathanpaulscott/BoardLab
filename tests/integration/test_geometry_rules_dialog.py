"""The geometry reference displays model rules without applying preferences."""

import os
from unittest import TestCase

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QDoubleSpinBox,
    QPushButton,
    QTextBrowser,
)

from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, MODES, SECTION, SIDE, TOP
from boardlab.model.rules import MODE_DESCRIPTIONS, POINT_RULES
from boardlab.views.dialogs.geometry_rules import GeometryRules
from boardlab.views.main_window import Editor


class GeometryRulesDialogTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_reference_shows_model_rules_and_is_read_only(self):
        dialog = GeometryRules(None)
        self.addCleanup(dialog.close)
        dialog.show()
        reference = dialog.findChild(QTextBrowser)
        self.assertTrue(reference.isReadOnly())
        self.assertEqual(tuple(MODE_DESCRIPTIONS), MODES)
        text = reference.toPlainText()
        for rule in POINT_RULES:
            for value in (rule.label, ", ".join(rule.modes), rule.anchor, rule.handles):
                self.assertIn(value, text)
        for mode, description in MODE_DESCRIPTIONS.items():
            self.assertIn(mode, text)
            self.assertIn(description, text)
        QTest.keyClicks(reference, "edit")
        self.assertEqual(reference.toPlainText(), text)

    def test_sidebar_tracks_live_api_rules(self):
        window = Editor(initial_board=Board())
        self.addCleanup(window.close)
        window.show()
        seen = set()
        for key in (
            (TOP, APEX, 0),
            (SIDE, BASE, 2),
            (SIDE, "Rail", 0),
            (SIDE, DECK, 1),
            (SECTION, BASE, 2),
            (SECTION, APEX, 2),
            (SECTION, "Rail", 2),
        ):
            window.select(key)
            policy = window.editing.point_rules()
            seen.add(policy.rule)
            menu = window.mode
            self.assertEqual(menu.currentText(), policy.mode)
            self.assertEqual(menu.toolTip(), policy.hint)
            self.assertEqual(menu.isEnabled(), len(policy.modes) > 1)
            enabled = tuple(
                menu.itemText(i) for i in range(menu.count()) if menu.model().item(i).isEnabled()
            )
            self.assertEqual(enabled, policy.modes)
            for (part, axis), field in window.fields.items():
                self.assertEqual(field.isEnabled(), not policy.locks(part)[axis])
        self.assertEqual(seen, set(POINT_RULES))

    def test_preferences_keep_unsaved_choices_and_preview(self):
        window = Editor(initial_board=Board())
        self.addCleanup(window.close)
        window.show()
        initial = window.prefs.show_saved_outline, window.prefs.line_percent
        observed = []

        def inspect():
            preferences = self.app.activeModalWidget()
            try:
                outline = preferences.findChild(QCheckBox, "showSavedOutline")
                outline.click()
                preferences.findChild(QDoubleSpinBox, "linePercent").setValue(135)
                preferences.findChild(QPushButton, "geometryRules").click()
                dialog = preferences.findChild(GeometryRules)
                observed.append(dialog.isVisible())
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Close).click()
                observed.append(preferences.isVisible() and not dialog.isVisible())
                observed.append(outline.isChecked())
                observed.append(window.prefs.show_saved_outline)
                observed.append(window.prefs.line_percent)
            finally:
                preferences.reject()

        QTimer.singleShot(0, inspect)
        window.preferences()
        self.assertEqual(observed, [True, True, not initial[0], initial[0], 135])
        self.assertEqual((window.prefs.show_saved_outline, window.prefs.line_percent), initial)
        self.assertFalse(window.history.past)
        self.assertFalse(window.app.documents.dirty)
