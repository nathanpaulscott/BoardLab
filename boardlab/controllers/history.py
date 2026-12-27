"""Snapshot history for geometry and selection, excluding display preferences."""

from collections.abc import Callable
from copy import deepcopy
from typing import NamedTuple

from boardlab.controllers.events import Change, Changes
from boardlab.model.board import Board
from boardlab.model.entities import APEX
from boardlab.state.document import Document
from boardlab.state.workspace import Key, Workspace


class Snapshot(NamedTuple):
    board: Board
    key: Key
    station: int
    part: str | None
    reset_reference: Board | None = None


class History:
    """One drag can have many previews but only one saved starting state."""

    def __init__(self, document: Document, workspace: Workspace, changes: Changes):
        self.document, self.workspace, self.changes = document, workspace, changes
        self.past: list[Snapshot] = []
        self.future: list[Snapshot] = []
        self.pending: Snapshot | None = None
        self.finalize: Callable[[Board], None] = lambda board: None

    def clear(self) -> None:
        self.past.clear()
        self.future.clear()
        self.pending = None

    def snapshot(self, *, reset: bool = False) -> Snapshot:
        s = self.workspace.selection
        # Only Reset crosses document identities. Ordinary undo must still
        # compare against a Save made after the edit being undone.
        reference = self.document.reference if reset else None
        return Snapshot(deepcopy(self.document.board), s.key, s.station, s.part, reference)

    def restore(self, state: Snapshot) -> None:
        s = self.workspace.selection
        # Measurements have their own undo stack. A Reset changes board identity.
        current = self.document.board
        if current.longitudinal[APEX].id == state.board.longitudinal[APEX].id:
            state.board.guides = current.guides
            live = {s.guide_id: s.guides for s in current.slices}
            for section in state.board.slices:
                section.guides = live.get(section.guide_id, section.guides)
        if state.reset_reference is not None:
            self.document.reference = state.reset_reference
        self.document.board = state.board
        s.key, s.station, s.part = state.key, state.station, state.part
        self.changes.emit(Change.STRUCTURE)

    def record(self, old: Snapshot, *, structural: bool = False) -> None:
        b = self.document.board
        try:
            self.finalize(b)
        except Exception:
            self.restore(old)
            raise
        if (
            old.board.slices != b.slices
            or old.board.longitudinal != b.longitudinal
            or old.board.fin_boxes != b.fin_boxes
            or old.board.length != b.length
        ):
            self.past.append(old)
            del self.past[:-100]
            self.future.clear()
        self.changes.emit(Change.STRUCTURE if structural else Change.GEOMETRY)

    def undo(self) -> None:
        self.travel(False)

    def redo(self) -> None:
        self.travel(True)

    def travel(self, redo: bool) -> None:
        self.cancel_drag()
        src, dst = (self.future, self.past) if redo else (self.past, self.future)
        if src:
            dst.append(self.snapshot(reset=src[-1].reset_reference is not None))
            self.restore(src.pop())

    def begin_drag(self) -> None:
        if self.pending is not None:
            raise RuntimeError("A drag is already active")
        self.pending = self.snapshot()

    def end_drag(self) -> None:
        old, self.pending = self.pending, None
        if old is not None:
            self.record(old)

    def cancel_drag(self) -> None:
        old, self.pending = self.pending, None
        if old is not None:
            self.restore(old)
