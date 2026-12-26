"""Document edits share one rollback and history boundary, including live drags."""

from collections.abc import Callable
from copy import deepcopy

from boardlab.controllers.events import Change
from boardlab.controllers.history import History, Snapshot
from boardlab.controllers.interpolation import preview
from boardlab.controllers.selection import SelectionController
from boardlab.model.board import Board
from boardlab.model.constraints import slice_mode
from boardlab.model.entities import APEX, BASE, SECTION, SIDE, TOP
from boardlab.model.fins import FinBox
from boardlab.model.measurements import stringer
from boardlab.state.workspace import Key, Preferences


class EditingController:
    def __init__(self, history: History, selection: SelectionController, preferences: Preferences):
        self.history = history
        self.document = history.document
        self.workspace = history.workspace
        self.selection = selection
        self.current = selection.state
        self.preferences = preferences

    @property
    def board(self) -> Board:
        return self.document.board

    def apply(
        self,
        fn: Callable[[], object],
        *,
        structural: bool = False,
        preserve: bool = False,
        compare: bool = False,
        view: str | None = None,
    ) -> None:
        """Rollback partially executed edits, including unexpected model errors."""
        if self.history.pending is not None:
            raise RuntimeError("Finish the active drag before editing")
        old = self.history.snapshot()
        try:
            fn()
            if structural and not preserve:
                self.current.part = "anchor"
            self.selection.reconcile()
        except Exception:
            self.history.restore(old)
            raise
        self.history.record(
            old, compare=compare or not structural, view=view, structural=structural
        )

    def replace(self, board: Board) -> None:
        """Replace geometry while preserving topology and the current selection."""

        def install() -> None:
            self.document.board = board

        self.apply(install, structural=True, preserve=True)

    def scale_board(self, factor: float) -> None:
        if factor != 1:
            self.replace(self.board.scaled(factor))

    def update_fin_boxes(self, boxes: list[FinBox]) -> None:
        if boxes != self.board.fin_boxes:

            def install() -> None:
                self.board.fin_boxes = list(boxes)

            self.apply(install, structural=True, preserve=True)

    def move_control_point(self, key: Key, part: str, target: complex) -> None:
        self.apply(lambda: self.board.change(key, part, target), view=key[0])

    def _move_part(self, part: str, target: complex, old: Snapshot | None = None) -> None:
        """Low-level edit inside apply or a drag, relative to its initial baseline."""
        base = None
        key = self.current.key
        if old is not None:
            self.workspace.before_view, self.workspace.before = key[0], old.board
            chain, i = old.board.chain(*key)
            base = chain[i]
        self.board.change(key, part, target, baseline=base)
        view, name, _ = key
        if old and part in ("incoming", "outgoing") and self.board.can_toggle(name, view):
            previous = old.board.projection(name, view)
            current = self.board.projection(name, view)
            if current.curve == previous.curve:
                current.tangent_auto = previous.tangent_auto

    def update_drag(self, part: str, target: complex) -> None:
        old = self.history.pending
        if old is None:
            raise RuntimeError("No active drag")
        try:
            self._move_part(part, target, old)
            preview(self.board)
        except Exception:
            self.history.cancel_drag()
            raise
        self.history.changes.emit(Change.DRAG)

    def copy_profile(self) -> None:
        self.workspace.profile = deepcopy(self.board.slices[self.current.station].points)

    def paste_profile(self) -> None:
        profile = self.workspace.profile
        if profile is not None and self.workspace.preview is None:
            self.apply(
                lambda: self.board.paste_profile(profile, self.current.station), view=SECTION
            )

    def set_tangent_mode(self, mode: str) -> None:
        self.apply(lambda: self.board.change(self.current.key, "mode", mode))

    def auto_tangents(self, view: str, name: str, automatic: bool = True) -> None:
        self.apply(
            lambda: self.board.set_tangent_auto(view, name, automatic, defer=True), view=view
        )

    def commit_field(self, part: str, axis: int, text: str) -> None:
        """Preserve unrounded coordinates when accepting a rounded display field."""
        units = self.preferences.units
        key = self.current.key
        points, i = self.board.chain(*key)
        p = points[i].at(part)
        val = units.read(text)
        shown = p.imag if axis else self.display_x(p.real, key[0])
        if val == units.read(units.show(shown)):
            return
        if not axis and key[0] != SECTION and self.preferences.along_stringer:
            self.apply(lambda: self._move_measured_x(part, val))
        else:
            self.move_control_point(
                key, part, complex(p.real, val) if axis else complex(val, p.imag)
            )

    def nudge(self, direction: complex, step: float) -> None:
        part = self.current.part
        if not part or self.selection.inactive():
            return
        key = self.current.key
        points, i = self.board.chain(*key)
        a = points[i]
        target = a.at(part)
        if target is None:
            return
        axis = int(bool(direction.imag))
        if part == "anchor" and self.board.locks(*key)[axis]:
            return
        fixed = slice_mode(key[0], key[1])
        if fixed and axis != int(fixed == "Vertical"):
            return
        if not fixed and part != "anchor" and a.mode in ("Vertical", "Horizontal", "Fixed angle"):
            if abs(a.direction.imag if axis else a.direction.real) < 1e-12:
                return
        if not axis and key[0] != SECTION and self.preferences.along_stringer:
            distance = self.display_x(target.real) + step * direction.real
            self.apply(lambda: self._move_measured_x(part, distance))
        else:
            self.move_control_point(key, part, target + step * direction)

    def display_x(self, x: float, view: str = TOP) -> float:
        """Convert projected X to ruler mm. Slice horizontal values are already Y."""
        if self.preferences.along_stringer and view != SECTION:
            return stringer(self.board).distance(x)
        return x

    def projected_x(self, distance: float) -> float:
        """Convert a longitudinal ruler reading in mm back to model X."""
        return (
            stringer(self.board).projected(distance)
            if self.preferences.along_stringer
            else distance
        )

    def _move_measured_x(self, part: str, distance: float) -> None:
        """Resolve an X entered in the active ruler, including rocker edits.

        The bottom stringer defines the distance scale. When it moves, solve against
        each trial board's own ruler. Keep the best feasible projected X if a
        constraint prevents an exact match.
        """
        view, name, _ = self.current.key
        points, i = self.board.chain(*self.current.key)
        pt = points[i]
        start = pt.at(part)

        def target(x: float) -> complex:
            """Preserve the tangent line for fixed-angle handles as X changes."""
            if part != "anchor" and pt.mode == "Fixed angle" and abs(pt.direction.real) > 1e-10:
                return pt.p + (x - pt.p.real) / pt.direction.real * pt.direction
            return complex(x, start.imag)

        x = self.projected_x(distance)
        if (view, name) == (SIDE, BASE):
            # Moving the rocker also moves the ruler. Evaluate trials on a
            # detached copy, then commit only the closest feasible edit.
            best_error, best_x = float("inf"), x
            previous = None
            for _ in range(10):
                trial = deepcopy(self.board)
                trial.change(self.current.key, part, target(x))
                actual = trial.curve(BASE, SIDE)[i].at(part).real
                error = stringer(trial).distance(actual) - distance
                if abs(error) < best_error:
                    best_error, best_x = abs(error), x
                if abs(error) < 1e-7:
                    break
                if previous is None:
                    new_x = x - error
                else:
                    px, pe = previous
                    if abs(error - pe) < 1e-10:
                        break
                    new_x = x - error * (x - px) / (error - pe)
                if not 0 <= new_x <= self.board.length:
                    break
                previous, x = (x, error), new_x
            x = best_x
        self._move_part(part, target(x))

    def toggle(self, n: str, v: str, on: bool) -> None:
        """Transfer axis ownership and reveal a newly enabled guide."""

        def edit() -> None:
            self.board.set_projection_editable(n, v, on)
            if on:
                self.workspace.hidden.discard((v, n))

        self.apply(edit, structural=True, preserve=True)

    def insert_curve(self, after: str, n: str, t: float) -> None:
        def edit() -> None:
            if "→" in n or len(n) > 18:
                raise ValueError("Use at most 18 characters without arrows")
            self.board.insert_longitudinal_curve(after, n, t)
            self.current.key = (SECTION, n, self.current.station)

        self.apply(edit, structural=True)

    def add_guide_at(self, v: str, n: str, x: float) -> None:
        """Insert and select an independent knot on an editable projection."""

        def edit() -> None:
            self.current.key = (v, n, self.board.insert_projection_knot(n, v, x))

        self.apply(edit, structural=True)

    def add_slice_at(self, x: float) -> None:
        """Make a design station at projected X and select it in Slice."""

        def edit() -> None:
            self.current.station = self.board.insert_slice(x)
            self.current.key = (SECTION, self.current.key[1], self.current.station)

        self.apply(edit, structural=True)

    def remove_slice_at(self, index: int) -> None:
        """Delete an interior station and reconcile the selection and slice viewport."""
        if not self.board.can_remove_slice(index):
            return

        def edit() -> None:
            b = self.board
            current = b.slices[self.current.station]
            v, n, k = self.current.key
            # Find the previous locked selection by X after reindexing.
            anchor_x = None
            if self.selection.inactive():
                pts, j = self.board.chain(*self.current.key)
                anchor_x = pts[j].p.real
            b.remove_slice(index)
            self.current.station = min(
                range(len(b.slices)), key=lambda j: abs(b.slices[j].x - current.x)
            )
            new = b.slices[self.current.station]
            if v == SECTION:
                self.current.key = (SECTION, n, self.current.station)
                if current is not new:
                    self.current.part = None
            elif anchor_x is not None:
                saved = b.curve(n, v)
                j = next((j for j, a in enumerate(saved) if a.p.real == anchor_x), None)
                if j is None:
                    self.current.part = None
                self.current.key = (v, n, 0 if j is None else j)

        self.apply(edit, structural=True, preserve=True, compare=True)

    def remove_anchor(self, key: Key | None = None) -> None:
        """Remove a longitudinal knot or a whole section family according to the view."""
        key = self.current.key if key is None else key
        if not self.board.can_remove(*key):
            return
        v, n, i = key

        def edit() -> None:
            if v == SECTION:
                self.board.remove_longitudinal_curve(n)
                self.workspace.hidden.discard((TOP, n))
                self.workspace.hidden.discard((SIDE, n))
                if self.current.key[1] == n:
                    self.current.part = None
                    self.current.key = (SECTION, APEX, self.current.station)
            else:
                self.board.remove_projection_knot(n, v, i)
                if self.current.key[:2] == key[:2]:
                    if self.current.key == key:
                        self.current.part = None
                    if self.current.key[2] >= i:
                        self.current.key = (v, n, self.current.key[2] - 1)

        self.apply(edit, structural=True, preserve=True, compare=True)
