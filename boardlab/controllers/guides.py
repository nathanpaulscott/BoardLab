"""Manage one immutable series per plane or slice surface, with separate guide undo."""

from collections.abc import Iterable

from boardlab.controllers.events import Change, Changes
from boardlab.controllers.guide_exchange import Entry, prepare, unit_code
from boardlab.controllers.selection import SelectionController
from boardlab.io import guide_csv
from boardlab.io.guide_points import pairs_text, parse_pairs
from boardlab.model.entities import APEX, BASE, SIDE, TOP
from boardlab.model.guides import AXES, LOWER, UPPER, boundary, checked
from boardlab.model.measurements import stringer
from boardlab.state.document import Document
from boardlab.units import Units


class Guides:
    def __init__(
        self, document: Document, changes: Changes, selection: SelectionController
    ) -> None:
        self.document = document
        self.selection = selection
        self.targets = {TOP: APEX, SIDE: BASE}
        self.units: dict[str, Units] = {}
        self.changes = changes
        self.identity = document.board.longitudinal[APEX].id
        self.past: list[Entry] = []
        self.future: list[Entry] = []
        self.hidden: set[str] = set()
        self.along = {TOP: False, SIDE: False}
        self.drag: tuple[str, tuple[complex, ...]] | None = None
        self.selected: tuple[str, int] | None = None
        self.recent = False
        self.active_id = self.station_id()
        changes.subscribe(self.changed)

    def changed(self, kind: Change) -> None:
        identity = self.document.board.longitudinal[APEX].id
        if self.active_id != self.station_id():
            # A station shortcut during a drag cancels the uncommitted sample.
            if self.drag and identity == self.identity:
                key, old = self.drag
                if key in (UPPER, LOWER):
                    for section in self.document.board.slices:
                        if section.guide_id == self.active_id:
                            section.guides[key] = old
                else:
                    self._set(key, old)
            self.selected = self.drag = None
            self.active_id = self.station_id()
        if kind == Change.DOCUMENT or identity != self.identity:
            self.past.clear()
            self.future.clear()
            self.hidden.clear()
            self.targets.update({TOP: APEX, SIDE: BASE})
            self.units.clear()
            self.along.update({TOP: False, SIDE: False})
            self.selected = self.drag = None
            self.identity = identity
        if kind in (Change.DOCUMENT, Change.GEOMETRY, Change.STRUCTURE, Change.DRAG):
            self.recent = False

    def station_id(self) -> str:
        return self.document.board.slices[self.selection.state.station].guide_id

    def ref(self, key: str) -> str:
        """Resolve the active surface once before recording an undoable change."""
        return f"{key}:{self.station_id()}" if key in (UPPER, LOWER) else key

    def visible_sets(self) -> dict[str, tuple[complex, ...]]:
        b = self.document.board
        sets = {**b.guides, **b.slices[self.selection.state.station].guides}
        return {key: points for key, points in sets.items() if key not in self.hidden}

    def _storage(self, ref: str) -> dict[str, tuple[complex, ...]]:
        board = self.document.board
        if ":" not in ref:
            return board.guides
        identity = ref.split(":")[1]
        return next(s.guides for s in board.slices if s.guide_id == identity)

    def points(self, key: str) -> tuple[complex, ...]:
        return self._storage(self.ref(key)).get(key.split(":")[0], ())

    def convert(self, key: str, p: complex, along: bool, inward: bool = False) -> complex:
        if along and AXES[key].startswith("X"):
            ruler = stringer(self.document.board)
            return complex(ruler.projected(p.real) if inward else ruler.distance(p.real), p.imag)
        return p

    def change_ruler(self, key: str, along: bool, *, keep_values: bool) -> None:
        """Keep physical positions or reinterpret exact readings under the new ruler."""
        old = self.along[key]
        if old == along:
            return
        points = self.points(key)
        if keep_values and points:
            updated = tuple(
                self.convert(key, self.convert(key, p, old), along, inward=True) for p in points
            )
            self._set(key, updated)
            self._record(Entry({key: points}, {key: old}))
        self.along[key] = along
        self.changes.emit(Change.GUIDES)

    def import_text(self, key: str, text: str, units: Units, along: bool = False) -> None:
        pts = parse_pairs(text, key, units)
        if len(set(pts)) != len(pts):
            raise ValueError("Repeated measurement in this set.")
        self.replace(key, tuple(self.convert(key, p, along, True) for p in pts))

    def export_text(
        self, key: str, rows: Iterable[int], units: Units, along: bool = False, delimiter: str = ","
    ) -> str:
        pts = self.points(key)
        return pairs_text(
            [self.convert(key, pts[i], along) for i in rows if 0 <= i < len(pts)], units, delimiter
        )

    def _set(self, key: str, points: tuple[complex, ...]) -> None:
        data = self._storage(self.ref(key))
        key = key.split(":")[0]
        if points:
            data[key] = checked(key, points)
        else:
            data.pop(key, None)

    def _record(self, entry: Entry) -> None:
        self.past.append(entry)
        del self.past[:-100]
        self.future.clear()
        self.recent = True

    def replace(self, key: str, points: tuple[complex, ...], select: int | None = None) -> None:
        old = self.points(key)
        if old != points:
            self._set(key, points)
            self._record(Entry({self.ref(key): old}))
        self.selected = (key, select) if select is not None else None
        self.changes.emit(Change.GUIDES)

    def begin(self, key: str, i: int) -> None:
        self.selected = (key, i)
        self.drag = (key, self.points(key))
        self.changes.emit(Change.GUIDES)

    def move(self, p: complex) -> None:
        if self.selected and max(abs(p.real), abs(p.imag)) <= 1e6:
            key, i = self.selected
            self.place(key, p, i, canvas=True)

    def finish(self, cancel: bool = False) -> None:
        if self.drag:
            key, old = self.drag
            self.drag = None
            current = self.points(key)
            self._set(key, old)
            self.replace(
                key, old if cancel else current, self.selected[1] if self.selected else None
            )

    def can_travel(self, redo: bool = False) -> bool:
        """An edit to a deleted slice waits until board undo restores the slice."""
        stack = self.future if redo else self.past
        live = {s.guide_id for s in self.document.board.slices}
        return bool(stack) and all(
            ":" not in ref or ref.split(":")[1] in live for ref in stack[-1].points
        )

    def travel(self, redo: bool = False) -> None:
        self.finish(True)
        src, dst = (self.future, self.past) if redo else (self.past, self.future)
        if self.can_travel(redo):
            dst.append(self._install(src.pop()))
            self.recent = True
            self.changes.emit(Change.GUIDES)

    def _install(self, entry: Entry) -> Entry:
        """Swap a validated change with its inverse, preserving unrelated sets."""
        inverse = Entry(
            {k: self.points(k) for k in entry.points},
            {k: self.along[k] for k in entry.rulers},
            {k: self.units.get(k) for k in entry.units},
            {k: self.targets[k] for k in entry.targets},
            self.station_id() if entry.station is not None else None,
        )
        for key, points in entry.points.items():
            self._set(key, points)
        self.along.update(entry.rulers)
        self.targets.update(entry.targets)
        for key, units in entry.units.items():
            if units is None:
                self.units.pop(key, None)
            else:
                self.units[key] = units
        self.selected = None
        if entry.station is not None and entry.station != inverse.station:
            for i, s in enumerate(self.document.board.slices):
                if s.guide_id == entry.station:
                    self.selection.station(i)
                    break
        return inverse

    def import_csv(self, text: str, key: str, default: Units) -> tuple[float, float] | None:
        """Return requested and selected projected mm only for a substitution."""
        entry = prepare(self.document.board, text)
        if entry is None:
            self.import_text(
                key, text, self.units.get(self.ref(key), default), self.along.get(key, False)
            )
            return None
        self._record(self._install(entry))
        self.changes.emit(Change.GUIDES)

        return entry.substitution

    def export_csv(self, default: Units, active: str, order: list[int]) -> str:
        board = self.document.board
        groups = {}
        sets: list[tuple[str, str, float | None]] = [(key, key, None) for key in (TOP, SIDE)]
        sets.extend(
            (key, f"{key}:{s.guide_id}", s.x) for s in board.slices for key in (UPPER, LOWER)
        )
        for key, ref, x in sets:
            pts = self.points(ref)
            if not pts:
                continue
            units = self.units.get(ref, default)
            along = self.along.get(key, False)
            station = None
            if key in self.targets:
                if (
                    self.targets[key] not in board.longitudinal
                    or key not in board.longitudinal[self.targets[key]].editable
                ):
                    raise ValueError(f"Select an editable {key} target before exporting.")
            else:
                assert x is not None
                station = x / units.factor
            meta = guide_csv.Context(
                unit_code(units),
                str(along) if key in self.along else "",
                self.targets.get(key, ""),
                station,
            )
            indices = order if ref == self.ref(active) else list(range(len(pts)))
            if sorted(indices) != list(range(len(pts))):
                raise ValueError("Measurements changed. Refresh the table and export again.")
            groups[key, station, meta.units] = (
                meta,
                [self.convert(key, pts[i], along) / units.factor for i in indices],
            )
        return guide_csv.encode(groups)

    def endpoint(self, key: str, y: float) -> complex | None:
        return boundary(
            self.document.board, key, self.selection.state.station, y, self.targets.get(key, "")
        )

    def locked(self, key: str, p: complex) -> bool:
        # Allow tiny round-off from decimal unit conversion at an endpoint.
        for y in (0.0, float("inf")):
            anchor = self.endpoint(key, y)
            if anchor is not None and abs(p - anchor) < 1e-8:
                return True
        return False

    def place(
        self, key: str, p: complex, index: int | None = None, *, canvas: bool = False
    ) -> bool:
        """Shared policy for table edits, clicks, nudges and drag samples."""
        pts = self.points(key)
        i = len(pts) if index is None else index
        if canvas and key in (TOP, SIDE):
            p = complex(min(max(0, p.real), self.document.board.length), p.imag)
        if i < len(pts):
            initial = self.drag[1][i] if self.drag else pts[i]
            if self.locked(key, initial) and not self.drag:
                return False
            if abs(p - initial) < 1e-9:
                p = initial
        anchor = self.endpoint(key, p.real)
        if anchor is not None:
            p = anchor
        if any(j != i and abs(other - p) < 1e-8 for j, other in enumerate(pts)):
            return False
        updated = pts[:i] + (p,) + pts[i + 1 :]
        if updated == pts:
            return False
        if self.drag:
            self._set(key, updated)
            self.changes.emit(Change.GUIDES)
        else:
            self.replace(key, updated, i)
        return True
