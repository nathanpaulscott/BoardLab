"""Document lifecycle shared by the desktop and scripted clients."""

from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile

from boardlab.controllers.events import Change
from boardlab.controllers.history import History
from boardlab.io.s3dx import digest, load_s3dx, save_s3dx, snapshot
from boardlab.io.shape3d import export_shape, load_shape, remember_geometry
from boardlab.model.board import Board
from boardlab.model.entities import APEX, SECTION
from boardlab.state.workspace import Preferences

DEFAULT_BOARD = Path(__file__).resolve().parents[2] / "examples" / "NFB-v4.s3dx"


def default_board() -> Board:
    """Read fresh geometry from the bundled plain Shape3D template."""
    return load_shape(DEFAULT_BOARD.read_bytes())


def prepare_import(history: History, board: Board) -> None:
    """Complete missing curves before establishing the export baseline."""
    history.finalize(board)
    remember_geometry(board)


def atomic_write(path: Path, data: bytes) -> None:
    """Replace only after a complete write. Desktop uses QSaveFile instead."""
    stream = NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class DocumentController:
    """Own save identity, change detection, recovery and safe export destinations."""

    def __init__(self, history: History, preferences: Preferences):
        self.history, self.preferences = history, preferences
        self.state = history.document
        self._mark_saved()

    def _mark_saved(self) -> None:
        """Keep the display reference in step with the clean document."""
        self.state.capture_reference()
        self.state.saved = self.signature()

    def signature(self) -> str:
        return digest(snapshot(self.state.board, self.state.styles))

    @property
    def dirty(self) -> bool:
        return self.signature() != self.state.saved

    def open(
        self,
        path: str | Path,
        standard_only: bool = False,
        confirm: Callable[[], bool] | None = None,
    ) -> str | None:
        """Validate before prompting, then open the version left on disk by the prompt."""
        p = Path(path)
        raw = p.read_bytes()
        b, styles, warning = load_s3dx(raw, standard_only=standard_only)
        if confirm is not None:
            if not confirm():
                return None
            # Save or Save As can replace the candidate, even through a different path.
            latest = p.read_bytes()
            if latest != raw:
                b, styles, warning = load_s3dx(latest, standard_only=standard_only)
        h, d = self.history, self.state
        prepare_import(h, b)
        w = h.workspace
        h.clear()
        w.hidden.clear()
        w.preview = None
        d.styles = self.preferences.default_styles if styles is None else styles
        d.board = b
        s = w.selection
        s.station = len(b.slices) // 2
        s.key, s.part = (SECTION, APEX, s.station), "anchor"
        d.path = p if styles is not None else None
        d.import_name = None if d.path else p.name
        d.stem = p.stem + ("_BoardLab" if not d.path and p.suffix.lower() == ".s3dx" else "")
        self._mark_saved()
        h.changes.emit(Change.DOCUMENT)
        return warning

    def save_as(
        self, path: str | Path, writer: Callable[[Path, bytes], None] = atomic_write
    ) -> None:
        p = Path(path)
        if p.suffix.lower() != ".s3dx":
            raise ValueError("Save the board with an .s3dx extension.")
        d = self.state
        data = save_s3dx(d.board, d.styles, along_stringer=self.preferences.along_stringer)
        writer(p, data)
        self.history.forget_destination(p)
        d.path, d.stem, d.import_name = p, p.stem, None
        self._mark_saved()
        self.history.changes.emit(Change.SAVED)

    def export(
        self,
        path: str | Path,
        cad_options: tuple[int, int, int, int, int] | None = None,
        writer: Callable[[Path, bytes], None] = atomic_write,
    ) -> None:
        p = Path(path)
        d = self.state
        if d.path and p.resolve() == d.path.resolve():
            raise ValueError(
                "Choose another name for the export so the editable S3DX stays intact."
            )
        if cad_options is None:
            data = export_shape(d.board, along_stringer=self.preferences.along_stringer)
        else:
            try:
                from boardlab.io.freecad_export import export_fc
            except ImportError as ex:
                raise ValueError(
                    "Install FreeCAD export dependencies with python -m pip install -r requirements-cad.txt\n"
                    + str(ex)
                ) from ex
            data = export_fc(d.board, *cad_options, title=p.stem)
        writer(p, data)
        self.history.forget_destination(p)

    def set_curve_style(self, name: str, style: dict) -> None:
        """Style changes affect native persistence but stay outside geometry undo."""
        if style:
            self.state.styles[name] = dict(style)
        else:
            self.state.styles.pop(name, None)
        self.history.changes.emit(Change.STYLE)

    def clear_line_widths(self) -> None:
        for style in self.state.styles.values():
            style.pop("width", None)
        self.history.changes.emit(Change.STYLE)
