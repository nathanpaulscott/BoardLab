"""Reconcile projections and slices in the direction specified by ownership."""

from boardlab.model.bezier import (
    LongitudinalPoint,
    reference_span,
    release_runs,
    slope_blend,
    value,
)
from boardlab.model.constraints import limit
from boardlab.model.entities import APEX, BASE, DECK, SIDE, TOP


def samples(board, name, view):
    """Project each section anchor into an X/Y or X/Z sample in section order."""
    return [
        complex(s.x, s.points[name].p.real if view == TOP else s.points[name].p.imag)
        for s in board.slices
    ]


def reference_projection(board, name, view):
    """Reconcile slice ordinates with existing knots only on a real edit.

    Merge by exact X so section samples take precedence while extra projection positions
    survive. Return new points with calculated tangents. refresh_locked restores
    manual handles afterwards.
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


def calculate_tangents(board, pts, view):
    """Calculate only automatic handles on the supplied longitudinal knots.

    In Top, scale the Apex handle height by the local fraction of half-width. In
    Side, interpolate the two stringer slopes by height within the local thickness.
    Reference spans use the target projection's own knot spacing.
    """
    primary = board.curve(APEX if view == TOP else DECK, view)
    bottom = board.curve(BASE, SIDE)
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        xs = a.p.real, b.p.real
        upper = reference_span(primary, *xs)
        lower = reference_span(bottom, *xs) if view == SIDE else None
        for k, (pt, part) in enumerate(((a, "outgoing"), (b, "incoming"))):
            if not pt.tangent_auto:
                continue
            if view == TOP:
                width = value(primary, pt.p.real)
                fraction = pt.p.imag / width if width > 1e-9 else 0
                vector = complex(upper[k].real, upper[k].imag * max(0, min(1, fraction)))
            else:
                base = value(bottom, pt.p.real)
                thickness = value(primary, pt.p.real) - base
                fraction = (pt.p.imag - base) / thickness if abs(thickness) > 1e-9 else 0.5
                vector = slope_blend(lower[k], upper[k], max(0, min(1, fraction)))
            setattr(pt, part, vector)
    for pt in pts:
        if pt.tangent_auto:
            pt.mode, pt.direction = "Continuous", 1
            if (
                pt.incoming
                and pt.outgoing
                and abs((pt.incoming.conjugate() * pt.outgoing).imag) > 1e-7
            ):
                pt.mode = "Angular"


def refresh_locked(board, name, view):
    """Rebuild a slice-driven projection and restore manual tangents by X.

    Leave editable projections alone. Rebuilding replaces the knot list, so callers
    holding a selection should resolve it again through chain.
    """
    feature = board.longitudinal[name]
    if not feature.supports(view) or view in feature.editable:
        return
    release_runs(board.knots(name, view))
    pts = board.reference_projection(name, view)
    saved = {a.p.real: a for a in board.knots(name, view) if not a.tangent_auto}
    for i, pt in enumerate(pts):
        if pt.p.real not in saved:
            continue
        pt.copy_tangents(saved[pt.p.real])
        for part in ("incoming", "outgoing"):
            vector = getattr(pt, part)
            if vector is not None:
                setattr(pt, part, limit(pts, i, part, vector))
    feature.define(view, pts)


def reset_tangents(board, points, view, index):
    """Use this projection's own knot spacing and leave unrelated points alone."""
    release_runs(points, index)
    if index is None:
        for pt in points:
            pt.tangent_auto = True
        board.calculate_tangents(points, view)
    else:
        reference = [LongitudinalPoint(pt.p) for pt in points]
        board.calculate_tangents(reference, view)
        points[index].copy_tangents(reference[index])


def set_tangent_auto(board, view, name, index=None, automatic=True):
    """Change one point or reset the entire projection, including locked projections."""
    if not board.can_toggle(name, view):
        raise ValueError("This curve has no automatic tangent reference")
    feature = board.longitudinal[name]
    pts = board.curve(name, view)
    if automatic:
        board.reset_tangents(pts, view, index)
    elif view in feature.editable and index is not None:
        pts[index].tangent_auto = False
    else:
        raise ValueError("Select an editable projection point first")
    if view in feature.editable:
        board.sync(name, view)


def refresh_dependents(board, view):
    """Refresh all slice-driven curves after a reference changes in this view."""
    for n in board.names:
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
