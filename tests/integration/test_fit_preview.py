"""Exercise the real Qt worker handoff with a controllable calculation."""

import os
import time
import unittest
from concurrent.futures import CancelledError
from threading import Event, get_ident
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox

from boardlab.model.curve_fitting import solve
from boardlab.model.entities import SIDE
from boardlab.views.dialogs import guide_fit
from boardlab.views.main_window import Editor


class FitPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.e = Editor()
        self.addCleanup(self.e.close)
        self.e.show()
        self.e.guide_tools.open()
        self.d = self.e.guide_tools.dialog
        self.f = self.d.fit
        self.d.table.replace_text(f"0,60\n100,55\n600,10\n1200,16\n{self.e.board.length},111")
        self.app.processEvents()

    def wait_until(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(condition(), self.d.status.text())

    def test_responsive_locked_preview_and_cursor_stack(self):
        d, f = self.d, self.f
        self.assertFalse(f.findChildren(QCheckBox))
        original = self.e.app.documents.signature()
        started, release = Event(), Event()
        threads = []

        def delayed(board, options, *, cancelled):
            threads.append(get_ident())
            started.set()
            release.wait(7)
            return board, True

        self.app.setOverrideCursor(Qt.CrossCursor)
        self.addCleanup(self.app.restoreOverrideCursor)
        with patch.object(guide_fit, "solve", delayed):
            f.preview.click()
            try:
                tick = Event()
                QTimer.singleShot(0, tick.set)
                self.wait_until(lambda: tick.is_set() and started.is_set())
                self.assertNotEqual(threads[0], get_ident())
                self.assertTrue(f.busy)
                self.assertEqual(self.app.overrideCursor().shape(), Qt.WaitCursor)
                self.assertTrue(f.progress.isVisible() and f.progress.isEnabled())
                self.assertEqual((f.progress.minimum(), f.progress.maximum()), (0, 0))
                for w in (
                    self.e.views[SIDE],
                    self.e.stations,
                    d.tabs,
                    d.table,
                    d.undo,
                    d.target,
                    f.weight,
                    f.slider,
                    f.preview,
                    f.apply_button,
                ):
                    self.assertFalse(w.isEnabled(), w)
                self.assertTrue(f.cancel.isEnabled())
                d.undo.click()
                QTest.keyClick(d, Qt.Key_Z, Qt.ControlModifier)
                f.start()
                self.assertEqual(self.e.app.documents.signature(), original)
                self.assertEqual(len(threads), 1)
            finally:
                release.set()
            self.wait_until(lambda: not f.busy)
        self.assertFalse(f.progress.isVisible())
        self.assertEqual(self.app.overrideCursor().shape(), Qt.CrossCursor)
        self.assertTrue(f.apply_button.isEnabled() and f.preview.isEnabled())
        self.assertNotIn("Missing", f.stats.text())
        self.assertTrue(d.table.isEnabled() and self.e.views[SIDE].isEnabled())
        self.assertFalse(d.redo.isEnabled())
        self.assertFalse(self.e.undo.isEnabled())
        self.assertEqual(self.e.app.documents.signature(), original)

    def test_failure_and_dispatch_error_restore_controls(self):
        f = self.f
        for target in ("solve", "QThreadPool"):
            with self.subTest(target=target), patch.object(guide_fit, target) as mock:
                if target == "solve":
                    mock.side_effect = ValueError("Failed fit")
                else:
                    mock.globalInstance.return_value.start.side_effect = RuntimeError("Failed fit")
                f.preview.click()
                self.wait_until(lambda: not f.busy)
                self.assertEqual(self.d.status.text(), "Failed fit")
                self.assertIsNone(self.app.overrideCursor())
                self.assertIsNone(f.controller.preview)
                self.assertFalse(f.apply_button.isEnabled() or f.progress.isVisible())
                self.assertTrue(self.e.isEnabled() and self.d.table.isEnabled())
                self.assertTrue(f.preview.isEnabled() and f.slider.isEnabled())

    def test_cancel_close_and_superseded_result(self):
        f = self.f
        # Retain the jobs until we explicitly deliver their results.
        with patch.object(guide_fit, "QThreadPool"):
            f.preview.click()
            old = f.job
            f.cancel.click()
            self.assertTrue(old.cancelled.is_set())
            self.assertFalse(f.busy)
            self.assertTrue(self.e.isEnabled())
            self.assertIsNone(self.app.overrideCursor())
            f.preview.click()
            new = f.job
            f.complete(old.revision, (old.board, True))
            self.assertIs(f.job, new)
            self.assertFalse(self.d.table.isEnabled())
            self.assertEqual(self.app.overrideCursor().shape(), Qt.WaitCursor)
            f.controller.cancel()
            f.complete(new.revision, (new.board, True))
            self.assertFalse(f.busy)
            self.assertIsNone(f.controller.preview)
            self.assertIsNone(self.app.overrideCursor())
            f.preview.click()
            self.d.close()
            self.assertTrue(self.e.isEnabled())
            self.assertFalse(f.busy)
            self.assertIsNone(self.app.overrideCursor())
            self.e.guide_tools.open()
            f.preview.click()
            self.e.close()
            self.assertFalse(f.busy)
            self.assertIsNone(self.app.overrideCursor())

    def test_solver_cancellation_keeps_measurements_and_board(self):
        before = self.e.app.documents.signature()
        with self.assertRaises(CancelledError):
            solve(self.e.board, self.f.options(), cancelled=lambda: True)
        self.assertEqual(self.e.app.documents.signature(), before)
