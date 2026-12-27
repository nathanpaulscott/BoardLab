import os
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from tests.fixtures import LEGACY_BOARD

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QRadioButton

from boardlab.views.main_window import Editor


@skipUnless(find_spec("scipy"), "Numerical fits require SciPy")
class InterpolationPreferences(TestCase):
    @patch("boardlab.controllers.document.DEFAULT_BOARD", LEGACY_BOARD)
    def test_cancel_apply_and_restart(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as temp:
            settings = QSettings(str(Path(temp) / "prefs.ini"), QSettings.IniFormat)
            window = Editor(settings)
            choices = []

            def choose(accept):
                dialog = app.activeModalWidget()
                choices[:] = [b.objectName() for b in dialog.findChildren(QRadioButton)]
                dialog.findChild(QRadioButton, "interpolation_original").click()
                if accept:
                    dialog.accept()
                else:
                    dialog.reject()

            QTimer.singleShot(0, lambda: choose(False))
            window.preferences()
            self.assertCountEqual(
                choices,
                ["interpolation_original", "interpolation_blending", "interpolation_solver"],
            )
            self.assertEqual(window.prefs.interpolation, "solver")
            self.assertIn("Superset solver", window.app.interpolation.summary)
            self.assertFalse(window.app.documents.dirty)
            self.assertFalse(window.history.past)
            QTimer.singleShot(0, lambda: choose(True))
            window.preferences()
            self.assertEqual(window.prefs.interpolation, "original")
            self.assertEqual(len(window.history.past), 1)
            window.settings = None
            window.close()
            reopened = Editor(settings)
            self.assertEqual(reopened.prefs.interpolation, "original")
            self.assertFalse(reopened.app.documents.dirty)
            self.assertFalse(reopened.history.past)
            reopened.close()
