"""Snapshot history for geometry and selection, excluding display preferences."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from boardlab.controllers.events import Change, Changes
from boardlab.model.board import Board
from boardlab.model.entities import APEX
from boardlab.state.document import Document
from boardlab.state.workspace import Key, Workspace


@dataclass
class ResetState:
    """Document fields that travel only when undo or redo crosses a Reset."""

    path: Path | None
    stem: str
    import_name: str | None
    saved: str
    reference: Board
    styles: dict


class Snapshot(NamedTuple):
    board: Board
    key: Key
    station: int
    part: str | None
    reset: ResetState | None = None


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
        d = self.document
        # Only Reset crosses document identities. Ordinary undo must still
        # compare against a Save made after the edit being undone.
        identity = None
        if reset:
            identity = ResetState(
                d.path, d.stem, d.import_name, d.saved, d.reference, deepcopy(d.styles)
            )
        return Snapshot(deepcopy(d.board), s.key, s.station, s.part, identity)

    def forget_destination(self, path: Path) -> None:
        """A save or export can replace a different document still in Reset history."""
        for state in (*self.past, *self.future):
            identity = state.reset
            if identity and identity.path and identity.path.resolve() == path.resolve():
                identity.path = None
                identity.saved = ""

    def restore(self, state: Snapshot) -> None:
        s = self.workspace.selection
        # Measurements have their own undo stack. A Reset changes board identity.
        d = self.document
        current = d.board
        if state.reset is not None:
            identity = state.reset
            d.path, d.stem, d.import_name = identity.path, identity.stem, identity.import_name
            d.saved, d.reference, d.styles = identity.saved, identity.reference, identity.styles
        elif current.longitudinal[APEX].id == state.board.longitudinal[APEX].id:
            state.board.guides = current.guides
            live = {s.guide_id: s.guides for s in current.slices}
            for section in state.board.slices:
                section.guides = live.get(section.guide_id, section.guides)
        d.board = state.board
        s.key, s.station, s.part = state.key, state.station, state.part
        self.changes.emit(Change.DOCUMENT if state.reset else Change.STRUCTURE)

    def record(self, old: Snapshot, *, structural: bool = False) -> None:
        b = self.document.board
        try:
            self.finalize(b)
        except Exception:
            self.restore(old)
            raise
        if (
            old.reset is not None
            or old.board.slices != b.slices
            or old.board.longitudinal != b.longitudinal
            or old.board.fin_boxes != b.fin_boxes
            or old.board.length != b.length
        ):
            self.past.append(old)
            del self.past[:-100]
            self.future.clear()
        if old.reset is not None:
            self.changes.emit(Change.DOCUMENT)
        else:
            self.changes.emit(Change.STRUCTURE if structural else Change.GEOMETRY)

    def undo(self) -> None:
        self.travel(False)

    def redo(self) -> None:
        self.travel(True)

    def travel(self, redo: bool) -> None:
        self.cancel_drag()
        src, dst = (self.future, self.past) if redo else (self.past, self.future)
        if src:
            dst.append(self.snapshot(reset=src[-1].reset is not None))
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
