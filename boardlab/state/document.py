"""Document identity is independent of transient interaction state."""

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
