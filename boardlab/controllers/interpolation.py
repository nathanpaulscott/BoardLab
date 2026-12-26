"""Preview proportional tangents and resolve automatic projections at edit boundaries."""

from collections.abc import Callable
from copy import deepcopy
from time import perf_counter

from boardlab.controllers.history import History
from boardlab.model.board import Board
from boardlab.model.entities import APEX
from boardlab.model.geometry import section_extents
from boardlab.model.longitudinal.registry import METHODS, fit_projection
from boardlab.state.workspace import Preferences


def comparison(board: Board) -> str:
    """Check the actual transverse outline at and between stations for comparison."""
    worst = 0.0
    for a, b in zip(board.slices, board.slices[1:]):
        for i in range(33):
            section = board.section_at(a.x + (b.x - a.x) * i / 32)
            excess = section_extents(section).half_width - section.points[APEX].p.real
            worst = max(worst, excess)
    return f"{board.dimensions().litres:.4f} L · sampled excess beyond Apex {worst:.3f} mm"


def pending_curves(board: Board, force: bool = False) -> list[tuple[str, str]]:
    return [
        (name, view)
        for name, feature in board.longitudinal.items()
        for view, projection in feature.projections.items()
        if projection.tangent_auto
        and (projection.pending or (force and not projection.editable))
    ]


def preview(board: Board) -> None:
    """Use the proportional method during a drag, leaving the final fit pending."""
    for name, view in pending_curves(board):
        fit_projection(board, name, view, "original", preview=True)


class Interpolation:
    def __init__(self, history: History, preferences: Preferences) -> None:
        self.history = history
        self.preferences = preferences
        self.run: Callable[[Callable[[], None]], None] = lambda work: work()
        self.summary = ""

    def select(self, method: str) -> None:
        """Apply a preference change to this board as one undoable geometry edit."""
        if method not in METHODS:
            raise ValueError("Unknown interpolation method")
        if self.history.pending is not None:
            raise RuntimeError("Finish the active drag before changing interpolation")
        old = self.history.snapshot()
        self.resolve(self.history.document.board, method)
        self.preferences.interpolation = method
        self.history.record(old)

    def resolve_ghost(self, board: Board) -> None:
        """Fit a comparison import without replacing the active board's report."""
        self._fit(board)

    def resolve(self, board: Board, method: str | None = None) -> None:
        """Without an explicit method only process affected preview projections."""
        report = self._fit(board, method)
        if report or board is not self.history.document.board:
            self.summary = report

    def _fit(self, board: Board, method: str | None = None) -> str:
        force = method is not None
        method = self.preferences.interpolation if method is None else method
        keys = pending_curves(board, force)
        if not keys:
            if force:
                return "No non-editable curves with automatic tangents to recalculate."
            return ""
        candidate = deepcopy(board)
        start = perf_counter()
        warnings: list[str] = []
        label = METHODS[method][0]
        details = ""

        def compute() -> None:
            nonlocal details
            for name, view in keys:
                fit_projection(candidate, name, view, method, warnings=warnings)
            if force:
                details = comparison(candidate)

        self.run(compute)
        selection = self.history.workspace.selection
        for name, view in keys:
            projection = board.projection(name, view)
            fitted = candidate.curve(name, view)
            if (
                board is self.history.document.board
                and selection.key[:2] == (view, name)
                and len(fitted) != len(projection.curve)
            ):
                # Restoring an earlier station shifts the selected knot's index.
                x = projection.curve[selection.key[2]].p.real
                index = next(i for i, p in enumerate(fitted) if p.p.real == x)
                selection.key = (view, name, index)
            projection.curve[:] = fitted
            projection.pending = False
            if projection.editable:
                # Only an explicit Auto command can queue an editable curve.
                board.sync(name, view)
        elapsed = (perf_counter() - start) * 1000
        summary = f"{label} · {len(keys)} projections · {elapsed:.0f} ms"
        return "\n".join(filter(None, [summary, details, *warnings]))
