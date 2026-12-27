"""Public application behaviours with no QApplication or event loop."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from boardlab.application import BoardLabApplication
from boardlab.controllers.events import Change
from boardlab.model.entities import APEX, BASE, DECK, SIDE, TOP
from boardlab.model.fins import starter

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "NFB-v4.s3dx"


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.app = BoardLabApplication()
        self.events = []
        self.app.changes.subscribe(self.events.append)

    def test_startup_and_reset_use_current_example(self):
        from boardlab.controllers.document import DEFAULT_BOARD
        from boardlab.controllers.interpolation import pending_curves
        from boardlab.io.shape3d import load_shape, parse

        self.assertEqual(DEFAULT_BOARD, EXAMPLE)
        raw = EXAMPLE.read_bytes()
        self.assertIsNone(parse(raw).find("BoardLab"))
        board = load_shape(raw)
        authored = {(APEX, TOP), (DECK, SIDE), (BASE, SIDE)}
        derived = {
            (name, view) for name in ("Deck 1", "Rail", "Bot 1", "Bot 2") for view in (TOP, SIDE)
        } | {(APEX, SIDE)}
        self.assertEqual(set(pending_curves(board)), derived)

        def check_template():
            current = self.app.document.board
            self.assertIsNone(self.app.document.path)
            self.assertEqual(current.slices, board.slices)
            self.assertFalse(pending_curves(current))
            for name, view in authored:
                self.assertTrue(current.projection(name, view).editable)
                self.assertEqual(current.curve(name, view), board.curve(name, view))
            for name, view in derived:
                p = current.projection(name, view)
                self.assertFalse(p.editable)
                self.assertTrue(p.tangent_auto)
                self.assertEqual([k.p for k in p.curve], board.samples(name, view))

        check_template()
        self.app.editing.scale_board(1.01)
        self.app.reset()
        check_template()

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
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        native = Path(folder.name) / "original.s3dx"
        a.documents.save_as(native)
        a.documents.open(native)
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
            self.assertEqual(a.document.path, native)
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

    def test_open_after_save_as_uses_new_bytes_and_respects_standard_import(self):
        a = self.app
        with TemporaryDirectory() as folder:
            path = Path(folder) / "chosen.s3dx"
            a.documents.export(path)
            a.editing.scale_board(1.1)
            length = a.document.board.length

            def save_as():
                a.documents.save_as(path)
                return True

            a.documents.open(path, confirm=save_as)
            self.assertEqual(a.document.path, path)
            self.assertEqual(a.document.board.length, length)
            self.assertFalse(a.documents.dirty)
            self.assertFalse(a.history.past)

            a.editing.scale_board(0.9)
            length = a.document.board.length
            a.documents.open(path, standard_only=True, confirm=save_as)
            self.assertIsNone(a.document.path)
            self.assertEqual(a.document.import_name, path.name)
            self.assertAlmostEqual(a.document.board.length, length)
            self.assertFalse(a.documents.dirty)

    def test_failed_open_validates_before_prompt_and_before_replacing_board(self):
        a = self.app
        with TemporaryDirectory() as folder:
            path = Path(folder) / "chosen.s3dx"
            invalid = b"<Root/>"
            path.write_bytes(invalid)
            with self.assertRaises(ValueError):
                a.documents.open(path, confirm=lambda: self.fail("Invalid file prompted"))
            a.documents.save_as(path)
            a.editing.scale_board(1.1)
            board = a.document.board

            def replace_file():
                path.write_bytes(invalid)
                return True

            with self.assertRaises(ValueError):
                a.documents.open(path, confirm=replace_file)
            self.assertIs(a.document.board, board)
            self.assertTrue(a.documents.dirty)
            self.assertEqual(len(a.history.past), 1)

    def test_reset_restores_each_saved_document_and_its_styles(self):
        a = self.app
        with TemporaryDirectory() as folder:
            first, second = Path(folder) / "first.s3dx", Path(folder) / "second.s3dx"
            a.documents.set_curve_style("Rail", {"width": 2.5})
            a.editing.scale_board(1.1)
            a.documents.save_as(first)
            a.reset()
            a.documents.clear_line_widths()
            a.documents.save_as(second)
            a.history.undo()
            self.assertEqual(a.document.path, first)
            self.assertEqual(a.document.stem, first.stem)
            self.assertEqual(a.document.styles["Rail"]["width"], 2.5)
            self.assertFalse(a.documents.dirty)
            a.history.redo()
            self.assertEqual(a.document.path, second)
            self.assertEqual(a.document.stem, second.stem)
            self.assertNotIn("width", a.document.styles["Rail"])
            self.assertFalse(a.documents.dirty)

    def test_reset_does_not_restore_overwritten_save_destination(self):
        a = self.app
        with TemporaryDirectory() as folder:
            path = Path(folder) / "reused.s3dx"
            a.editing.scale_board(1.1)
            a.documents.save_as(path)
            a.reset()
            a.documents.save_as(path)
            a.history.undo()
            self.assertIsNone(a.document.path)
            self.assertTrue(a.documents.dirty)
            a.history.redo()
            self.assertEqual(a.document.path, path)
            self.assertFalse(a.documents.dirty)

    def test_export_over_redo_destination_leaves_restored_board_unsaved(self):
        a = self.app
        with TemporaryDirectory() as folder:
            path = Path(folder) / "reused.s3dx"
            a.editing.scale_board(1.1)
            a.reset()
            a.documents.save_as(path)
            a.history.undo()
            a.documents.export(path)
            a.history.redo()
            self.assertIsNone(a.document.path)
            self.assertTrue(a.documents.dirty)

    def test_reset_cancels_drag_before_recording_document(self):
        a = self.app
        a.selection.select((TOP, APEX, 1))
        original = a.documents.signature()
        a.history.begin_drag()
        a.editing.update_drag("anchor", 950 + 260j)
        self.assertNotEqual(a.documents.signature(), original)
        a.reset()
        self.assertIsNone(a.history.pending)
        a.history.undo()
        self.assertEqual(a.documents.signature(), original)

    def test_saved_reference_survives_failed_operations_exports_and_reset_undo(self):
        a = self.app
        with TemporaryDirectory() as folder:
            path = Path(folder) / "board.s3dx"
            a.editing.scale_board(1.1)
            a.documents.save_as(path)
            self.assertEqual(self.events[-1], Change.SAVED)
            reference = a.document.reference
            self.assertIsNot(reference, a.document.board)
            self.assertEqual(reference.slices, a.document.board.slices)
            a.editing.scale_board(0.95)
            self.assertNotEqual(reference.slices, a.document.board.slices)
            a.documents.open(EXAMPLE, confirm=lambda: False)
            self.assertIs(a.document.reference, reference)
            with self.assertRaises(OSError):
                a.documents.save_as(Path(folder) / "missing" / "failed.s3dx")
            self.assertIs(a.document.reference, reference)
            a.documents.export(Path(folder) / "plain.s3dx")
            self.assertIs(a.document.reference, reference)
            a.reset()
            template = a.document.reference
            self.assertEqual(template.slices, a.document.board.slices)
            a.history.undo()
            self.assertIs(a.document.reference, reference)
            self.assertEqual(a.document.path, path)
            self.assertTrue(a.documents.dirty)
            a.history.undo()
            self.assertEqual(a.document.path, path)
            self.assertFalse(a.documents.dirty)
            a.history.redo()
            a.history.redo()
            self.assertIs(a.document.reference, template)
            self.assertIsNone(a.document.path)
            self.assertTrue(a.documents.dirty)
            a.documents.open(path)
            self.assertIsNot(a.document.reference, template)
            self.assertEqual(a.document.reference.slices, reference.slices)
            self.assertEqual(a.document.reference.longitudinal, a.document.board.longitudinal)
            self.assertFalse(a.documents.dirty)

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
