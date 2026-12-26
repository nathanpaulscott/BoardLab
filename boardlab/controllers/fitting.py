"""Preview lifetime and transactional application. Optimisation runs on a detached board."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from boardlab.controllers.editing import EditingController
from boardlab.controllers.events import Change
from boardlab.model.board import Board

if TYPE_CHECKING:
    from boardlab.model.curve_fitting import FitOptions


class Fitting:
    def __init__(self, editing: EditingController) -> None:
        self.editing = editing
        self.revision = 0
        self.preview: Board | None = None
        self.options: FitOptions | None = None
        editing.history.changes.subscribe(self.changed)

    def changed(self, kind: Change) -> None:
        if kind in (Change.GEOMETRY, Change.DOCUMENT, Change.DRAG, Change.STRUCTURE, Change.GUIDES):
            self.cancel()

    def cancel(self) -> None:
        self.revision += 1
        self.preview = None
        self.options = None

    def start(self, options: FitOptions) -> tuple[int, Board]:
        self.cancel()
        options.require_anchors(self.editing.board)
        self.options = options
        return self.revision, deepcopy(self.editing.board)

    def receive(self, revision: int, candidate: Board) -> bool:
        if revision != self.revision or self.options is None:
            return False
        self.preview = candidate
        return True

    def apply(self) -> None:
        if self.preview is None:
            raise ValueError("Preview the fit again first.")
        self.editing.replace(self.preview)
