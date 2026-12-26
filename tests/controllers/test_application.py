"""Public application behaviours with no QApplication or event loop."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from boardlab.application import BoardLabApplication
from boardlab.controllers.events import Change
from boardlab.model.entities import APEX, SIDE, TOP
from boardlab.model.fins import starter

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "BoardLab_demo.s3dx"


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.app = BoardLabApplication()
        self.events = []
        self.app.changes.subscribe(self.events.append)

    def test_drag_commit_and_cancel(self):
        a = self.app
        a.selection.select((TOP, APEX, 1))
        old = a.documents.signature()
        a.history.begin_drag()
        for step in range(1, 201):
            a.editing.update_drag("anchor", complex(950, 260 + step / 20))
        self.assertFalse(a.history.past)
        self.assertEqual(self.events.count(Change.DRAG), 200)
        a.history.end_drag()
        self.assertEqual(len(a.history.past), 1)
        self.assertEqual(self.events.count(Change.GEOMETRY), 1)
        committed = a.documents.signature()
        self.assertNotEqual(committed, old)
        a.history.begin_drag()
        a.editing.update_drag("anchor", 950 + 242j)
        a.history.cancel_drag()
        self.assertEqual(a.documents.signature(), committed)
        a.history.undo()
        self.assertEqual(a.documents.signature(), old)
        self.assertEqual(a.workspace.selection.key, (TOP, APEX, 1))
        a.history.redo()
        self.assertEqual(a.documents.signature(), committed)

    def test_failed_edit_restores_geometry_selection_and_redo(self):
        a = self.app
        a.editing.scale_board(0.8)
        a.history.undo()
        original = a.history.snapshot()

        def fail():
            a.document.board.insert_slice(610)
            a.workspace.selection.station = 0
            raise ValueError("trial edit")

        with self.assertRaisesRegex(ValueError, "trial edit"):
            a.editing.apply(fail)
        self.assertEqual(original.board.slices, a.document.board.slices)
        self.assertEqual(original.station, a.workspace.selection.station)
        self.assertFalse(a.documents.dirty)
        self.assertFalse(a.history.past)
        self.assertEqual(len(a.history.future), 1)

    def test_document_lifecycle_and_failed_writes(self):
        a = self.app
        a.documents.open(EXAMPLE)
        self.assertFalse(a.documents.dirty)
        a.editing.add_slice_at(511)
        self.assertTrue(a.documents.dirty)
        signature = a.documents.signature()
        a.documents.open(EXAMPLE, confirm=lambda: False)
        self.assertEqual(a.documents.signature(), signature)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "saved.s3dx"

            def fail(*args):
                raise OSError("write failed")

            with self.assertRaises(OSError):
                a.documents.save_as(path, fail)
            self.assertEqual(a.document.path, EXAMPLE)
            self.assertTrue(a.documents.dirty)
            a.documents.save_as(path)
            self.assertFalse(a.documents.dirty)
            with self.assertRaises(ValueError):
                a.documents.export(path)
            plain = path.with_name("plain.s3dx")
            a.documents.export(plain)
            self.assertEqual(a.document.path, path)
            a.documents.open(path)
            self.assertEqual(a.documents.signature(), signature)
            self.assertFalse(a.history.past)
            a.documents.open(plain)
            self.assertIsNone(a.document.path)

    def test_ghost_and_selection_are_isolated(self):
        a = self.app
        other = BoardLabApplication()
        a.ghost.load(EXAMPLE)
        a.ghost.move(SIDE, 10 + 12j)
        a.selection.visibility(APEX, TOP, False)
        a.selection.scan(825)
        a.selection.stop_scan()
        a.scale(100, 98)
        self.assertFalse(a.documents.dirty)
        self.assertFalse(a.history.past)
        self.assertIsNone(other.ghost.board)
        self.assertFalse(other.workspace.hidden)
        self.assertNotIn(Change.GEOMETRY, self.events)

    def test_scaling_and_hardware_share_history(self):
        a = self.app
        original = list(a.document.board.fin_boxes)
        self.assertEqual(len(original), 2)
        a.editing.update_fin_boxes([starter(a.document.board, True)])
        a.editing.scale_board(1.1)
        self.assertEqual(len(a.history.past), 2)
        a.history.undo()
        self.assertEqual(len(a.document.board.fin_boxes), 1)
        a.history.undo()
        self.assertEqual(a.document.board.fin_boxes, original)
        self.assertFalse(a.documents.dirty)

    def test_bounded_history_and_no_op(self):
        a = self.app
        for j in range(110):
            a.editing.move_control_point((TOP, APEX, 1), "anchor", complex(950, 270 + j * 0.01))
        self.assertEqual(len(a.history.past), 100)
        a.history.undo()
        a.editing.apply(lambda: None)
        self.assertEqual(len(a.history.future), 1)
