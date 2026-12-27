"""Document identity is independent of transient interaction state."""

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

from boardlab.model.board import Board


@dataclass
class Document:
    board: Board
    styles: dict = field(default_factory=dict)
    path: Path | None = None
    stem: str = "BoardLab"
    saved: str = ""
    import_name: str | None = None  # Display only. Plain and recovered boards have no path.
    reference: Board = field(init=False, repr=False)

    def capture_reference(self) -> None:
        """Detach the comparison geometry from live edits and ordinary undo."""
        self.reference = deepcopy(self.board)
