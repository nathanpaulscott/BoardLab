"""Join the active spans on either side of a deleted or deactivated point."""

from dataclasses import replace

from boardlab.model.bezier import Point, crossings, rebuild_run
from boardlab.model.entities import SECTION, TOP
from boardlab.model.fit_geometry import rebuild_at_fixed_x
from boardlab.model.fitting import joined_handles
from boardlab.model.rules import join_bounds


def _section_parameters(board, station, names, span, arms):
    """Place the subdivisions in order, respecting coordinates owned by guides."""
    a, b = span[0], span[-1]
    params = []
    locked = []
    vertical = a.p.real == b.p.real and not any(v.real for v in arms)
    for name, point in zip(names, span[1:-1]):
        y, z = board.projection_locks(SECTION, name, station)
        locked.append((point.p, y, z))
        # Prefer the old Y. Rotate the profile when the height is constrained.
        factor = -1j if (z and not y) or vertical else 1
        left = Point(a.p * factor, outgoing=arms[0] * factor)
        right = Point(b.p * factor, incoming=arms[1] * factor)
        target = point.p * factor
        choices = [
            (abs(pos - target), t)
            for t, pos in crossings(left, right, target.real)
            if not (y and (z or vertical)) or abs(pos - target) < 0.0001
        ]
        if choices:
            params.append(min(choices)[1])
        elif y or z:
            raise ValueError("The parent curve cannot meet the locked slice coordinate.")
        else:
            # An unconstrained point may lie outside the new profile.
            d = abs(point.p - a.p)
            params.append(d / (d + abs(point.p - b.p)) if d else 0.5)
    if any(s >= t for s, t in zip([0, *params], [*params, 1])):
        raise ValueError("Passive points must stay in order on the parent curve.")
    return params, locked


def join_knot(board, key, *, keep):
    """Fit the same parent for Remove and Passive. Return moved slice features."""
    view, name, station = key
    points, i = board.chain(*key)
    lo, hi = join_bounds(points, i, view, name)
    a, mid, b = points[lo], points[i], points[hi]
    if mid.mode == "Passive":
        # Removing a subdivision never refits its existing parent.
        if not keep:
            points.pop(i)
            a.split_outgoing = b.split_incoming = None
            if hi - lo > 2:
                remaining = points[lo + 1 : hi - 1]
                positions = [p.p for p in remaining]
                rebuild_run(points, lo, hi - 1)
                for pt, position in zip(remaining, positions):
                    pt.p = position
        return []

    # Drawing uses shorter split handles. The fit needs the two original
    # cubics, even when there are passive neighbours on both sides.
    active = [replace(pt, split_incoming=None, split_outgoing=None) for pt in (a, mid, b)]
    arms = joined_handles(*active, plan=view == TOP, section=view == SECTION)
    span = points[lo : hi + 1]
    if not keep:
        span.pop(i - lo)
    if view == SECTION:
        names = board.names[lo + 1 : hi]
        if not keep:
            names.remove(name)
        params, locked = _section_parameters(board, station, names, span, arms)

    a.outgoing, b.incoming = arms
    a.split_outgoing = b.split_incoming = None
    if keep:
        mid.mode = "Passive"
        mid.incoming = mid.outgoing = None
    else:
        points.pop(i)
    if len(span) == 2:
        return []
    if view != SECTION:
        rebuild_at_fixed_x(span, 0, len(span) - 1)
        return []
    for pt, t in zip(span[1:-1], params):
        pt.passive_u = t
    rebuild_run(span, 0, len(span) - 1)
    moved = []
    for n, pt, (old, y, z) in zip(names, span[1:-1], locked):
        # Keep exact source coordinates where only subdivision roundoff differs.
        pt.p = complex(
            old.real if y or abs(pt.p.real - old.real) < 1e-9 else pt.p.real,
            old.imag if z or abs(pt.p.imag - old.imag) < 1e-9 else pt.p.imag,
        )
        if pt.p != old:
            moved.append(n)
    return moved


def refresh_features(board, names):
    """Reconcile each affected projection once after the section edits."""
    for name in dict.fromkeys(names):
        for view in board.longitudinal[name].locked_views():
            board.refresh_locked(name, view)
