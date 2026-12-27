"""Composition root. Each instance has its own document, history and workspace."""

from boardlab.controllers.document import DocumentController, default_board, prepare_import
from boardlab.controllers.editing import EditingController
from boardlab.controllers.events import Changes
from boardlab.controllers.fitting import Fitting
from boardlab.controllers.ghost import GhostController
from boardlab.controllers.guides import Guides
from boardlab.controllers.history import History
from boardlab.controllers.interpolation import Interpolation
from boardlab.controllers.selection import SelectionController
from boardlab.controllers.underlays import Underlays
from boardlab.model.board import Board
from boardlab.model.entities import APEX, SECTION
from boardlab.model.longitudinal.registry import METHODS
from boardlab.state.document import Document
from boardlab.state.workspace import Preferences, Workspace


class BoardLabApplication:
    def __init__(
        self, *, initial_board: Board | None = None, interpolation: str = "original"
    ) -> None:
        if interpolation not in METHODS:
            raise ValueError("Unknown interpolation method")
        self.changes = Changes()
        self.document = Document(initial_board if initial_board is not None else default_board())
        self.preferences = Preferences(interpolation=interpolation)
        self.workspace = Workspace()
        self._select_middle_slice()
        self.history = History(self.document, self.workspace, self.changes)
        self.interpolation = Interpolation(self.history, self.preferences)
        self.history.finalize = self.interpolation.resolve
        if initial_board is None:
            prepare_import(self.history, self.document.board)
        else:
            # An injected board is already constructed. Adopting it must not
            # reshape it or leave construction work queued for the first edit.
            for feature in initial_board.longitudinal.values():
                for projection in feature.projections.values():
                    projection.pending = False
        self.documents = DocumentController(self.history, self.preferences)
        self.selection = SelectionController(self.document, self.workspace, self.changes)
        self.editing = EditingController(self.history, self.selection, self.preferences)
        self.ghost = GhostController(self.changes, self.interpolation.resolve_ghost)
        self.images = Underlays(self.changes)
        self.guides = Guides(self.document, self.changes, self.selection)
        self.fitting = Fitting(self.editing)

    def preview_scale(self, board_percent: float, ghost_percent: float) -> None:
        """Temporary drawing multipliers. Neither original geometry is changed."""
        self.workspace.scale_preview = board_percent / 100
        self.ghost.preview_ratio = ghost_percent / self.ghost.percent
        self.ghost.update()

    def clear_scale_preview(self) -> None:
        self.workspace.scale_preview = self.ghost.preview_ratio = 1.0
        self.ghost.update()

    def scale(self, board_percent: float, ghost_percent: float) -> None:
        """Prepare working geometry before committing independent ghost changes."""
        candidate = (
            self.document.board.scaled(board_percent / 100) if board_percent != 100 else None
        )
        if self.ghost.board is not None:
            self.ghost.set_scale(ghost_percent)
        if candidate is not None:
            self.editing.replace(candidate)

    def _select_middle_slice(self) -> None:
        s = self.workspace.selection
        s.station = len(self.document.board.slices) // 2
        name = "Deck 1" if "Deck 1" in self.document.board.longitudinal else APEX
        s.key, s.part = (SECTION, name, s.station), "anchor"

    def reset(self) -> None:
        """Start an unsaved template and keep the previous document available for undo."""
        board = default_board()
        prepare_import(self.history, board)
        self.history.cancel_drag()
        old = self.history.snapshot(reset=True)
        self.document.path, self.document.stem = None, "BoardLab"
        self.document.import_name, self.document.saved = None, ""
        self.workspace.hidden.clear()
        self.document.board = board
        self._select_middle_slice()
        self.document.capture_reference()
        self.history.record(old, structural=True)
