"""Insert and remove slices, projection knots and longitudinal features."""

from boardlab.model.bezier import (
    crossings,
    insert_knot,
    release_runs,
    split_at_x,
)
from boardlab.model.constraints import align_slice_point
from boardlab.model.entities import APEX, CORE, EPS, SECTION, SIDE, TOP, LongitudinalCurve
from boardlab.model.joins import join_knot, refresh_features
from boardlab.model.longitudinal.registry import join_automatic
from boardlab.model.rules import join_bounds


def insert_slice(board, x):
    """Insert a preview as a design section and return its sorted index.

    Editable projections keep their knots. Locked projections preserve pre-existing
    knots, rebuild automatic projections or split manual geometry at the new X.
    """
    if not 0 < x < board.length or any(abs(s.x - x) < EPS for s in board.slices):
        raise ValueError("Choose a new X inside the board")
    section = board.section_at(x)
    for name, point in section.points.items():
        align_slice_point(name, point)
    index = next(i for i, s in enumerate(board.slices) if s.x > x)
    board.slices.insert(index, section)
    for name, feature in board.longitudinal.items():
        for view in feature.locked_views():
            pts = feature.projections[view].curve
            existing = next((pt for pt in pts if pt.p.real == x), None)
            if existing is not None:
                # A knot that predates the section must survive its removal.
                existing.preserveOnSliceDeletion = True
            elif feature.projections[view].tangent_auto:
                board.refresh_locked(name, view)
            else:
                split_at_x(pts, x)
    return index


def can_remove_slice(board, index):
    """Allow interior deletion only if at least three sections will remain."""
    return len(board.slices) > 3 and 0 < index < len(board.slices) - 1


def remove_slice(board, index):
    """Drop a section, leaving independent projections and all other slices intact."""
    if not board.can_remove_slice(index):
        raise ValueError("Keep the tail, nose and at least one interior slice.")
    x = board.slices.pop(index).x
    for name, feature in board.longitudinal.items():
        for view in feature.locked_views():
            pts = feature.projections[view].curve
            i = next((i for i, a in enumerate(pts) if a.p.real == x), None)
            if i is None or pts[i].preserveOnSliceDeletion:
                continue
            release_runs(pts, i)
            a, mid, b = pts[i - 1 : i + 2]
            pts.pop(i)
            projection = feature.projections[view]
            # This is a local fit to the pre-deletion curve. A global refresh
            # here or at transaction close would immediately discard the fit.
            if projection.tangent_auto:
                a.outgoing, b.incoming = join_automatic(board, name, view, a, mid, b)
            projection.pending = False


def section_options(board, index, y, z):
    """Rank section intersections at absolute Y by proximity to the requested Z.

    Each result is (surface label, preceding feature, cubic parameter, height). A
    folded rail may provide several candidates on the same side of the Apex.
    """
    points = board.slices[index].points
    apex = board.names.index(APEX)
    choices = []
    for i, (a, b) in enumerate(zip(board.names, board.names[1:])):
        for t, p in crossings(points[a], points[b], abs(y)):
            choices.append(("Deck" if i < apex else "Bottom", a, t, p.imag))
    return sorted(choices, key=lambda option: abs(option[3] - z))


def insert_longitudinal_curve(board, after, name, t=0.5):
    """Add a named point to every section at the same local cubic parameter.

    Split the span following after in section order. Both new projections start
    locked so the resulting section anchors determine their ordinates.
    """
    if not 0 < t < 1:
        raise ValueError("Choose a point inside a segment")
    if not name.strip() or any(n.casefold() == name.casefold() for n in board.names):
        raise ValueError("Choose a unique name")
    i = board.names.index(after)
    if i == len(board.names) - 1:
        raise ValueError("Select the preceding segment")
    feature = LongitudinalCurve(name)
    entries = list(board.longitudinal.items())
    entries.insert(i + 1, (name, feature))
    updated = dict(entries)
    for s in board.slices:
        point = insert_knot(s.curve, i, t)
        s.points.bind(updated, feature, point)
    board.longitudinal = updated
    for view in (TOP, SIDE):
        board.refresh_locked(name, view)


def insert(board, name, view, x):
    """Split one editable projection at X and return the independent knot index."""
    points = board.editable_curve(name, view)
    if any(abs(a.p.real - x) < EPS for a in points):
        raise ValueError("Too close to another anchor")
    index = split_at_x(points, x)
    points[index].preserveOnSliceDeletion = True
    board.sync(name, view)
    return index


def _check_removal(board, view, name, index):
    """Apply structural limits in addition to the common join requirements."""
    if name not in board.longitudinal:
        raise ValueError("Unknown curve.")
    if view == SECTION:
        if name in CORE or not 0 <= index < len(board.slices):
            raise ValueError("Choose an added slice point.")
    else:
        points = board.longitudinal[name].active(view) or []
        if not 0 <= index < len(points):
            raise ValueError("Choose a point on an editable projection.")
        if len(points) <= 3:
            raise ValueError("Keep at least three points on the projection.")
    points, i = board.chain(view, name, index)
    join_bounds(points, i, view, name)


def can_remove(board, view, name, index):
    """Check the feature or projection deletion rules for a selection key."""
    try:
        _check_removal(board, view, name, index)
    except ValueError:
        return False
    return True


def remove(board, name, view, i):
    """Remove one interior projection knot and propagate the result to the slices.

    A passive deletion retains its parent cubic. An active deletion joins the
    neighbouring spans, which can require an approximate fit.
    """
    if view not in (TOP, SIDE):
        raise ValueError("Choose a Top or Side projection.")
    _check_removal(board, view, name, i)
    join_knot(board, (view, name, i), keep=False)
    board.sync(name, view)


def remove_longitudinal_curve(board, name):
    """Remove a non-core feature across all sections and refit each affected join."""
    if name in CORE or name not in board.names:
        raise ValueError("Choose an added slice point")
    moved = []
    for station in range(len(board.slices)):
        moved.extend(join_knot(board, (SECTION, name, station), keep=False))
    for section in board.slices:
        del section.points[name]
    del board.longitudinal[name]
    refresh_features(board, moved)
