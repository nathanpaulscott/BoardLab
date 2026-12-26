"""Stateless constraint manager. The board supplies the current topology."""

from math import copysign, sqrt

from boardlab.model.bezier import unit
from boardlab.model.entities import APEX, BASE, DECK, EPS, MODES, SECTION, SIDE, TOP


def limit(points, i, side, v):
    # With both controls inside the segment's X interval, X(t) is monotone.
    """Constrain a longitudinal handle vector to its adjoining X interval."""
    sign = 1 if side == "outgoing" else -1
    span = abs((points[i + sign].p - points[i].p).real)
    if v.real * sign < 0:
        return complex(0, v.imag)
    return v if abs(v.real) <= span else v * (span / abs(v.real))


def edit_handle(points, i, part, target, longitudinal, baseline=None):
    """Move one handle to an absolute target subject to the point mode.

    For continuous joins the opposite arm can rotate. A drag baseline supplies the
    original handles so returning to the starting position restores them exactly. Only
    longitudinal projections require monotone X.
    """
    a = points[i]
    if a.at(part) is None:
        return
    original = baseline or a
    if a.mode == "Continuous" and target == original.at(part):
        a.incoming, a.outgoing = original.incoming, original.outgoing
        return
    v = target - a.p
    if a.mode in MODES[2:5]:
        direction = a.direction
        v = direction * (v * direction.conjugate()).real
        if (
            longitudinal
            and a.mode == "Fixed angle"
            and v.real * (1 if part == "outgoing" else -1) < 0
        ):
            v = 0j
    if longitudinal:
        v = limit(points, i, part, v)
    opposite = "incoming" if part == "outgoing" else "outgoing"
    other = getattr(original, opposite)
    if a.mode == "Continuous" and v and other:
        # Continuous joins share a tangent line, never a handle length.
        direction = unit(v)
        if longitudinal:
            # Limit rotation instead of shortening the other handle when
            # its X projection would leave the adjoining segment.
            step = -1 if part == "outgoing" else 1
            span = abs((points[i + step].p - a.p).real)
            if abs(direction.real) * abs(other) > span:
                x = copysign(span / abs(other), direction.real)
                y = copysign(sqrt(max(0, 1 - x * x)), direction.imag or -other.imag)
                direction = complex(x, y)
                v = direction * abs(v)
        setattr(a, opposite, -direction * abs(other))
    elif a.mode not in ("Continuous", "Angular") and v and other:
        w = -unit(v) * abs(other)
        setattr(a, opposite, limit(points, i, opposite, w) if longitudinal else w)
    setattr(a, part, v)


def set_mode(points, i, mode, longitudinal):
    """Apply an active tangent mode and realign existing handles in place.

    Prefer the outgoing direction, then the reversed incoming direction, then the
    neighbouring chord. Passive transitions need the whole parent span and are handled
    by Board.change.
    """
    if mode not in MODES or mode == "Passive":
        raise ValueError(mode)
    a = points[i]
    if mode == a.mode:
        return
    v = a.outgoing or -(a.incoming or 0)
    if not v:
        v = points[min(i + 1, len(points) - 1)].p - points[max(0, i - 1)].p
    d = unit(v)
    if mode == "Horizontal":
        d = 1 if longitudinal or d.real >= 0 else -1
    if mode == "Vertical":
        d = 1j if d.imag >= 0 else -1j
    a.direction = d
    a.mode = mode
    for part, sign in (("incoming", -1), ("outgoing", 1)):
        old = getattr(a, part)
        if old is None:
            continue
        length = abs(old) or abs(points[i + sign].p - a.p) / 3
        w = old if mode == "Angular" and old else sign * d * length
        setattr(a, part, limit(points, i, part, w) if longitudinal else w)


def can_toggle(board, name, view):
    """Check whether the user can transfer control of this axis to or from slices."""
    return (
        view in (TOP, SIDE)
        and name in board.longitudinal
        and name not in (DECK, BASE)
        and (name != APEX or view == SIDE)
    )


def set_projection_editable(board, name, view, on):
    """Change projection ownership without resampling or replacing any knots."""
    if not board.can_toggle(name, view):
        raise ValueError("Permanent projection")
    board.longitudinal[name].projections[view].editable = bool(on)


def locks(board, view, name, index):
    """Return horizontal and vertical anchor locks, including passive status."""
    points, i = board.chain(view, name, index)
    if points[i].mode == "Passive" or slice_mode(view, name):
        return True, True
    return board.projection_locks(view, name, index)


def projection_locks(board, view, name, index):
    """Return axis locks from ownership and endpoint rules alone.

    This deliberately ignores passive status. Rebuilding a passive point may move
    it, but still has to respect coordinates owned by another view.
    """
    editable = board.longitudinal[name].editable
    if view == SECTION:
        return name in (DECK, BASE) or TOP in editable, SIDE in editable
    if view not in editable:
        return (True, True)
    return (index in (0, len(board.curve(name, view)) - 1), False)


def move_anchor(board, key, points, i, target):
    """Apply symmetry, ownership and X ordering before limiting nearby handles."""
    view = key[0]
    a = points[i]
    lock_h, lock_v = board.locks(*key)
    x = a.p.real if lock_h else target.real
    y = a.p.imag if lock_v else target.imag
    if view == SECTION:
        a.p = complex(max(0, x), y)
        return
    if not lock_h:
        x = max(points[i - 1].p.real + EPS, min(points[i + 1].p.real - EPS, x))
    if x != a.p.real:
        a.preserveOnSliceDeletion = True
    a.p = complex(x, max(0, y) if view == TOP else y)
    for j in range(max(0, i - 1), min(len(points), i + 2)):
        for side in ("incoming", "outgoing"):
            v = getattr(points[j], side)
            if v is not None:
                setattr(points[j], side, limit(points, j, side, v))


# Forward traversal goes from deck to rail to bottom stringer.
SLICE_AXES = {DECK: ("Horizontal", 1 + 0j), APEX: ("Vertical", -1j), BASE: ("Horizontal", -1 + 0j)}


def slice_mode(view, name):
    """Return the mandatory transverse mode without changing imported geometry."""
    if view == SECTION and name in SLICE_AXES:
        return SLICE_AXES[name][0]
    return None


def align_slice_point(name, point):
    """Keep each arm's length, with the incoming arm opposite the forward axis."""
    if name not in SLICE_AXES or point.mode == "Passive":
        return
    mode, axis = SLICE_AXES[name]
    if point.mode == mode and all(
        arm is None or arm == sign * axis * abs(arm)
        for arm, sign in ((point.incoming, -1), (point.outgoing, 1))
    ):
        return
    point.mode, point.direction = mode, axis
    for part, sign in (("incoming", -1), ("outgoing", 1)):
        arm = getattr(point, part)
        if arm is not None:
            setattr(point, part, sign * point.direction * abs(arm))
