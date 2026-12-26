"""Qt-independent board API. All public physical coordinates are millimetres.

Use longitudinal for design features, section_at for a detached preview and
move_control_point for constrained edits.
"""

from boardlab.model import (
    constraints,
    editing,
    geometry,
    interpolation,
    projections,
    template,
    topology,
)
from boardlab.model.bezier import (
    Point2D,
)
from boardlab.model.entities import CORE, SECTION, STATIONS, LongitudinalCurve, SectionPoints, Slice


class Board:
    """A symmetric board with ordered longitudinal features and design slices.

    The insertion order of longitudinal is the path from deck to bottom.
    Projected X orders slices independently of each projection's knot spacing.
    The controller owns selection, undo and redo. No UI objects are stored here.
    """

    length: float
    guides: dict[str, tuple[complex, ...]]

    def __init__(self, length=1950.0):
        template.initialise(self, length)

    @classmethod
    def from_layout(cls, length, names, ids=None):
        """Allocate imported geometry without constructing a demonstration board."""
        from math import isfinite

        if not isfinite(length) or length < 1:
            raise ValueError("Invalid length")
        board = cls.__new__(cls)
        board.length = length
        board.configure(names, ids)
        return board

    def scaled(self, factor):
        """Return an independent uniform copy about XYZ zero. Keep IDs and angles."""
        from copy import deepcopy
        from dataclasses import replace
        from math import isfinite

        if not isfinite(factor) or factor <= 0 or self.length * factor < 1:
            raise ValueError("Choose a positive scale giving a length of at least 1 mm.")
        board = deepcopy(self)
        board.length *= factor
        points = {}
        for feature in board.longitudinal.values():
            for projection in feature.projections.values():
                points.update((id(p), p) for p in projection.curve)
        for section in board.slices:
            section.x *= factor
            points.update((id(p), p) for p in section.points.values())
        for point in points.values():
            for attr in ("p", "incoming", "outgoing", "split_incoming", "split_outgoing"):
                vector = getattr(point, attr)
                if vector is not None:
                    setattr(point, attr, vector * factor)
        fields = ("x", "offset", "length", "width", "height", "radius", "fin_length", "dx", "dy")
        board.fin_boxes = [
            replace(box, **{key: getattr(box, key) * factor for key in fields})
            for box in board.fin_boxes
        ]
        return board

    def configure(self, names, ids=None):
        """Initialise a fresh curve registry for a template or document reader."""
        ids = ids or {}
        self.longitudinal = {}
        self.guides = {}
        self.fin_boxes = []  # Independent hardware, never an input to board geometry.
        seen = set()
        for name in names:
            feature = LongitudinalCurve(name, ids[name]) if name in ids else LongitudinalCurve(name)
            if not feature.id or feature.id in seen or name in self.longitudinal:
                raise ValueError("Duplicate curve identity")
            seen.add(feature.id)
            self.longitudinal[name] = feature
        self.slices = []

    @property
    def names(self):
        """Return the traversal order from the authoritative curve registry."""
        return list(self.longitudinal)

    def make_slice(self, x, points):
        """Bind named control points to permanent curve identifiers."""
        return Slice(x, SectionPoints(self.longitudinal, points))

    def by_id(self, curve_id):
        """Resolve a persistent feature ID even after insertion or renaming."""
        for curve in self.longitudinal.values():
            if curve.id == curve_id:
                return curve
        raise KeyError(curve_id)

    def rename_curve(self, curve_id, name):
        """Rename a custom feature without moving it or changing any point links."""
        curve = self.by_id(curve_id)
        old = curve.name
        if (
            old in CORE
            or not name.strip()
            or any(n != old and n.casefold() == name.casefold() for n in self.names)
        ):
            raise ValueError("Choose a unique custom curve name")
        curve.name = name
        self.longitudinal = {c.name: c for c in self.longitudinal.values()}
        for section in self.slices:
            section.points.relabel(old, name)

    def projection(self, name, view):
        """Return the projection or None for an inapplicable view."""
        return self.longitudinal[name].projections.get(view)

    def knots(self, name, view):
        """Return available knots while a projection is being constructed."""
        p = self.projection(name, view)
        return p.curve if p else ()

    def curve(self, name, view):
        """Get the live control points of an applicable projection."""
        return self.longitudinal[name].projections[view].curve

    def move_control_point(self, curve_id, view, index, position: Point2D, part="anchor"):
        """Move an anchor or absolute handle target in the selected view's plane.

        In Slice, index identifies a design slice. In Top and Side it selects
        a longitudinal knot. All edits pass through the same constraint rules.
        """
        if part not in ("anchor", "incoming", "outgoing"):
            raise ValueError("Unknown point part")
        self.change((view, self.by_id(curve_id).name, index), part, complex(position))

    def calculated_curves(self, intervals=400):
        """Sample five immutable display curves without changing design geometry."""
        return geometry.CalculatedCurves.from_samples(geometry.curve_samples(self, intervals))

    def dimensions(self):
        """Return calculated physical dimensions and volume in native units."""
        return geometry.dimensions(self)

    def section_at(self, x):
        """Return a detached read-only preview at projected X in mm."""
        return interpolation.section_at(self, x)

    def samples(self, name, view):
        """Project each section anchor into an X/Y or X/Z sample in section order."""
        return projections.samples(self, name, view)

    def reference_projection(self, name, view):
        """Reconcile slice ordinates with existing knots only on a real edit."""
        return projections.reference_projection(self, name, view)

    def calculate_tangents(self, pts, view):
        """Calculate only automatic handles on the supplied longitudinal knots."""
        return projections.calculate_tangents(self, pts, view)

    def refresh_locked(self, name, view):
        """Rebuild a slice-driven projection and restore manual tangents by X."""
        return projections.refresh_locked(self, name, view)

    def reset_tangents(self, points, view, index):
        """Use this projection's own knot spacing and leave unrelated points alone."""
        return projections.reset_tangents(self, points, view, index)

    def set_tangent_auto(self, view, name, index=None, automatic=True):
        """Change one point or reset the entire projection, including locked projections."""
        return projections.set_tangent_auto(self, view, name, index, automatic)

    def refresh_dependents(self, view):
        """Refresh all slice-driven curves after a reference changes in this view."""
        return projections.refresh_dependents(self, view)

    def editable_curve(self, name, view):
        """Return a writable projection or reject an edit to a locked projection."""
        pts = self.longitudinal[name].active(view)
        if pts is None:
            raise ValueError("Enable editing for this projection first.")
        return pts

    def sync(self, name, view):
        """Sample an editable projection at every section and update its owned axis."""
        return projections.sync(self, name, view)

    def can_toggle(self, name, view):
        """Check whether the user can transfer control of this axis to or from slices."""
        return constraints.can_toggle(self, name, view)

    def set_projection_editable(self, name, view, on):
        """Change projection ownership without resampling or replacing any knots."""
        return constraints.set_projection_editable(self, name, view, on)

    def slice_label(self, i):
        """Label exact quarter sections by position and others by sequence number."""
        x = self.slices[i].x
        for j, label in enumerate(STATIONS):
            if abs(x - j * self.length / 4) < 1e-8:
                return label
        return f"Slice {i + 1}"

    def insert_slice(self, x):
        """Insert a preview as a design section and return its sorted index."""
        return topology.insert_slice(self, x)

    def can_remove_slice(self, index):
        """Allow interior deletion only if at least three sections will remain."""
        return topology.can_remove_slice(self, index)

    def remove_slice(self, index):
        """Drop a section, leaving independent projections and all other slices intact."""
        return topology.remove_slice(self, index)

    def section_options(self, index, y, z):
        """Rank section intersections at absolute Y by proximity to the requested Z."""
        return topology.section_options(self, index, y, z)

    def insert_longitudinal_curve(self, after, name, t=0.5):
        """Add a named point to every section at the same local cubic parameter."""
        return topology.insert_longitudinal_curve(self, after, name, t)

    def insert_projection_knot(self, name, view, x):
        """Split one editable projection at X and return the independent knot index."""
        return topology.insert(self, name, view, x)

    def can_remove(self, view, name, index):
        """Check the feature or projection deletion rules for a selection key."""
        return topology.can_remove(self, view, name, index)

    def remove_projection_knot(self, name, view, i):
        """Remove one interior projection knot and propagate the result to the slices."""
        return topology.remove(self, name, view, i)

    def remove_longitudinal_curve(self, name):
        """Remove a non-core feature across all sections and refit each affected join."""
        return topology.remove_longitudinal_curve(self, name)

    def chain(self, view, name, index):
        """Resolve a selection to its ordered points and local point index.

        In Slice the input index chooses a section and name chooses the point. In Top
        or Side the name chooses a projection and index chooses its knot.
        """
        if view == SECTION:
            return [self.slices[index].points[n] for n in self.names], self.names.index(name)
        return self.curve(name, view), index

    def locks(self, view, name, index):
        """Return horizontal and vertical anchor locks, including passive status."""
        return constraints.locks(self, view, name, index)

    def projection_locks(self, view, name, index):
        """Return axis locks from ownership and endpoint rules alone."""
        return constraints.projection_locks(self, view, name, index)

    def make_passive(self, key):
        """Let the adjacent active anchors define a single cubic."""
        return editing.make_passive(self, key)

    def change(self, key, part, target, *, baseline=None):
        """Apply an anchor, handle or mode edit and propagate it to related curves."""
        return editing.change(self, key, part, target, baseline=baseline)

    def paste_profile(self, source, index):
        """Map an independent snapshot into the section's local Y/Z frame."""
        return editing.paste_profile(self, source, index)
