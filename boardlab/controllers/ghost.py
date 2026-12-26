"""Qt-free reference board and its independent comparison transforms."""

from collections.abc import Callable
from pathlib import Path

from boardlab.controllers.events import Change, Changes
from boardlab.io.s3dx import load_s3dx
from boardlab.model.board import Board
from boardlab.model.entities import SIDE, TOP, Slice
from boardlab.model.ghost_geometry import Pitch, RotatedSkin, sample_rows


class GhostController:
    """Reference state, rigid pose, display policy and temporary previews."""

    def __init__(self, changes: Changes, resolve: Callable[[Board], None]) -> None:
        self.changes = changes
        self.resolve = resolve
        self.board: Board | None = None
        self.display_board: Board | None = None
        self.path: Path | None = None
        self.percent, self.preview_ratio = 100.0, 1.0
        self.pitch: Pitch | None = None
        self.preview: Pitch | None = None
        self.skin: RotatedSkin | None = None
        self.rows: list | None = None
        self.visible = False
        self.hidden: set[tuple[str, str]] = set()
        self.colour = "#848c93"
        self.width = 0.7
        self.opacity = 50
        self.xyz = (0.0, 0.0, 0.0)
        self.selected: str | None = None
        self.drag: tuple[complex, tuple[float, float, float]] | None = None

    def update(self) -> None:
        self.changes.emit(Change.GHOST)

    def load(self, path: str | Path) -> str | None:
        """Replace the reference only after successful native or standard import."""
        path = Path(path)
        board, _, warning = load_s3dx(path.read_bytes())
        self.resolve(board)
        self.board, self.path = board, path
        self.display_board = board
        self.percent, self.preview_ratio = 100.0, 1.0
        self.rows = None
        self.hidden.clear()
        self.visible = True
        self.reset()
        return warning

    def unload(self) -> None:
        """Release the source, transformed display geometry and selection."""
        self.board = self.display_board = self.path = None
        self.percent, self.preview_ratio = 100.0, 1.0
        self.pitch = self.preview = self.skin = self.rows = None
        self.visible = False
        self.hidden.clear()
        self.reset()

    def set_scale(self, percent: float) -> None:
        """Scale from the file, then rotate about the scaled pivot, then shift."""
        if self.board is None or self.pitch is None:
            raise ValueError("Load a ghost before scaling")
        if percent == self.percent:
            return
        board = self.board if percent == 100 else self.board.scaled(percent / 100)
        pitch = Pitch(board, self.pitch.degrees)
        rows = list(sample_rows(board)) if pitch.degrees else None
        skin = RotatedSkin(board, pitch, rows) if rows is not None else None
        self.display_board, self.percent = board, percent
        self.pitch, self.rows, self.skin = pitch, rows, skin
        self.preview = None
        self.update()

    def preview_angle(self, degrees: float) -> None:
        """Only Side uses the provisional angle until Done."""
        if self.pitch is not None:
            self.preview = (
                Pitch(self.display_board, degrees) if degrees != self.pitch.degrees else None
            )
            self.changes.emit(Change.GHOST_SIDE)

    def finish_angle(self, commit: bool) -> None:
        """Build from unrotated rows. Preserve the last committed pose on failure."""
        if self.preview is None:
            return
        if commit:
            skin = None
            if self.preview.degrees:
                if self.rows is None:
                    self.rows = list(sample_rows(self.display_board))
                skin = RotatedSkin(self.display_board, self.preview, self.rows)
            self.pitch, self.skin = self.preview, skin
        self.preview = None
        self.update()

    def reset(self) -> None:
        self.pitch = Pitch(self.display_board, 0) if self.board is not None else None
        self.skin = self.preview = None
        self.xyz = (0.0, 0.0, 0.0)
        self.selected = self.drag = None
        self.update()

    def toggle(self) -> None:
        if self.board is not None:
            self.visible = not self.visible
            self.selected = self.drag = None
            self.update()

    def cancel(self) -> None:
        """Escape restores the original translation during a live drag."""
        if self.drag:
            self.xyz = self.drag[1]
        self.selected = self.drag = None
        self.update()

    def move(
        self, view: str, delta: complex, origin: tuple[float, float, float] | None = None
    ) -> None:
        """Top and Side share X but control different perpendicular axes."""
        x, y, z = self.xyz if origin is None else origin
        self.xyz = (
            x + delta.real,
            y + (delta.imag if view == TOP else 0),
            z + (delta.imag if view == SIDE else 0),
        )
        self.update()

    def section(self, working_x: float) -> Slice | list[tuple[complex, complex]] | None:
        """Return native section or rotated YZ segments, with no end clamping."""
        x = (working_x - self.xyz[0]) / self.preview_ratio
        if self.skin is not None:
            return self.skin.cut(x) or None
        if self.display_board is not None and 0 <= x <= self.display_board.length:
            return self.display_board.section_at(x)

        return None

    def set_visible_curve(self, key: tuple[str, str], on: bool) -> None:
        (self.hidden.discard if on else self.hidden.add)(key)
        self.update()

    def set_style(
        self, *, width: float | None = None, opacity: int | None = None, colour: str | None = None
    ) -> None:
        if width is not None:
            self.width = width
        if opacity is not None:
            self.opacity = opacity
        if colour is not None:
            self.colour = colour
        self.update()

    def begin_drag(self, view: str, position: complex) -> None:
        self.selected = view
        self.drag = (position, self.xyz)
        self.update()

    def drag_to(self, position: complex, *, release: bool = False) -> None:
        if self.drag is None or self.selected is None:
            return
        start, origin = self.drag
        if release:
            self.drag = None
        self.move(self.selected, position - start, origin)
