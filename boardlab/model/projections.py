"""Reconcile projections and slices in the direction specified by ownership."""

from boardlab.model.bezier import LongitudinalPoint, release_runs, split_at_x, value
from boardlab.model.constraints import limit
from boardlab.model.entities import TOP
from boardlab.model.longitudinal.reference import calculate_tangents as calculate_tangents
from boardlab.model.longitudinal.registry import fit_projection


def samples(board, name, view):
    """Project each section anchor into an X/Y or X/Z sample in section order."""
    return [
        complex(s.x, s.points[name].p.real if view == TOP else s.points[name].p.imag)
        for s in board.slices
    ]


def reference_projection(board, name, view):
    """Reconcile slice ordinates with existing knots only on a real edit.

    Merge by exact X so section samples take precedence while extra projection positions
    survive. Return reference handles as the initial estimate for an automatic fit.
    """
    existing = board.knots(name, view)
    anchors = {
        a.p.real: LongitudinalPoint(a.p, preserveOnSliceDeletion=a.preserveOnSliceDeletion)
        for a in existing
    }
    for sample in board.samples(name, view):
        if sample.real in anchors:
            anchors[sample.real].p = sample
        else:
            anchors[sample.real] = LongitudinalPoint(sample)
    pts = [anchors[x] for x in sorted(anchors)]
    board.calculate_tangents(pts, view)
    return pts


def refresh_locked(board, name, view):
    """Reconcile changed stations. Manual curves keep their current handle vectors."""
    feature = board.longitudinal[name]
    if not feature.supports(view) or view in feature.editable:
        return
    projection = feature.projections.get(view)
    if projection is not None and not projection.tangent_auto:
        points = projection.curve
        knots = {p.p.real: i for i, p in enumerate(points)}
        for sample in board.samples(name, view):
            i = knots.get(sample.real)
            if i is None:
                # An editable knot may have moved off its original station.
                # Only subdivide if the section actually moved away from the curve.
                if abs(value(points, sample.real) - sample.imag) < 1e-8:
                    continue
                i = split_at_x(points, sample.real)
                knots = {p.p.real: j for j, p in enumerate(points)}
            if points[i].p != sample:
                release_runs(points, i)
                points[i].p = sample
        return

    previous = board.knots(name, view)
    release_runs(previous)
    saved = {p.p.real: p for p in previous if p.mode == "Angular"}
    pts = board.reference_projection(name, view)
    for i, pt in enumerate(pts):
        if pt.p.real not in saved:
            continue
        pt.copy_tangents(saved[pt.p.real])
        for part in ("incoming", "outgoing"):
            vector = getattr(pt, part)
            neighbour = i + (1 if part == "outgoing" else -1)
            if vector is not None and 0 <= neighbour < len(pts):
                setattr(pt, part, limit(pts, i, part, vector))
    feature.define(view, pts, tangent_auto=True)
    feature.projections[view].pending = True


def set_tangent_auto(board, view, name, automatic, *, defer=False):
    """Manual freezes current handles. Explicit Auto can also refit an editable guide."""
    if not board.can_toggle(name, view):
        raise ValueError("This curve has no automatic tangent reference")
    if not isinstance(automatic, bool):
        raise TypeError("Choose automatic or manual for the whole projection")
    projection = board.projection(name, view)
    projection.tangent_auto = automatic
    projection.pending = automatic
    if automatic:
        release_runs(projection.curve)
        if not defer:
            fit_projection(board, name, view, "original")
            if projection.editable:
                board.sync(name, view)


def refresh_dependents(board, view):
    """A reference edit cannot change the shape of a manual projection."""
    for n in board.names:
        projection = board.projection(n, view)
        if projection and projection.tangent_auto:
            board.refresh_locked(n, view)


def sync(board, name, view):
    """Sample an editable projection at every section and update its owned axis.

    Top supplies Y and Side supplies Z. Preserve the other coordinate and the
    relative transverse handles. A changed permanent reference also affects the
    automatic tangents of locked projections in this view.
    """
    projection = board.editable_curve(name, view)
    for s in board.slices:
        a = s.points[name]
        c = value(projection, s.x)
        dest = complex(c, a.p.imag) if view == TOP else complex(a.p.real, c)
        if a.split_incoming is not None or a.split_outgoing is not None:
            if abs(dest - a.p) < 0.0001:
                continue
            release_runs([s.points[n] for n in board.names], board.names.index(name))
        a.p = dest

    if not board.can_toggle(name, view):
        board.refresh_dependents(view)
