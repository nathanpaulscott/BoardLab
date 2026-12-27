"""Apply the edit policy from rules.py to anchor and handle geometry."""

from math import copysign, sqrt

from boardlab.model.bezier import unit
from boardlab.model.entities import EPS, MODES, SECTION, TOP
from boardlab.model.rules import SLICE_ROLES


def limit(points, i, side, v):
    # With both controls inside the segment's X interval, X(t) is monotone.
    """Constrain a longitudinal handle vector to its adjoining X interval."""
    sign = 1 if side == "outgoing" else -1
    span = abs((points[i + sign].p - points[i].p).real)
    if v.real * sign < 0:
        return complex(0, v.imag)
    return v if abs(v.real) <= span else v * (span / abs(v.real))


def edit_handle(points, i, part, target, policy, baseline=None):
    """Move one handle to an absolute target subject to the point mode.

    For continuous joins the opposite arm can rotate. A drag baseline supplies the
    original handles so returning to the starting position restores them exactly. Only
    longitudinal projections require monotone X.
    """
    a = points[i]
    if a.at(part) is None:
        return
    original = baseline or a
    longitudinal = policy.view != SECTION
    endpoint = longitudinal and i in (0, len(points) - 1)
    if (endpoint or a.mode == "Continuous") and target == original.at(part):
        # Returning a drag to its start also restores a legacy endpoint label.
        a.mode = original.mode
        a.incoming, a.outgoing = original.incoming, original.outgoing
        return
    v = target - a.p
    if policy.slice_axis is not None:
        if target == a.at(part):
            return
        align_slice_point(policy.name, a, policy.mode)
        if policy.mode == "Angular":
            # The stringer handle stays on the modelled half of the slice.
            v = complex(max(0, v.real), v.imag)
        else:
            axis = policy.slice_axis * (1 if part == "outgoing" else -1)
            v = axis * max(0, (v * axis.conjugate()).real)
        setattr(a, part, v)
        return
    if endpoint:
        # Preserve the old file's controls until the single arm is actually edited.
        lock_x, lock_height = policy.locks(part)
        v = complex(0 if lock_x else v.real, 0 if lock_height else v.imag)
        v = limit(points, i, part, v)
        if v != getattr(a, part):
            a.mode = policy.mode
            setattr(a, part, v)
        return
    if policy.mode in ("Vertical", "Horizontal", "Fixed angle"):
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
        length = abs(old)
        if not length and 0 < i < len(points) - 1:
            length = abs(points[i + sign].p - a.p) / 3
        w = old if mode == "Angular" and old else sign * d * length
        setattr(a, part, limit(points, i, part, w) if longitudinal else w)


def set_projection_editable(board, name, view, on):
    """Change projection ownership without resampling or replacing any knots."""
    if not board.can_toggle(name, view):
        raise ValueError("Permanent projection")
    board.longitudinal[name].projections[view].editable = bool(on)


def move_anchor(view, points, i, target, locks):
    """Apply symmetry, ownership and X ordering before limiting nearby handles."""
    a = points[i]
    lock_h, lock_v = locks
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


def align_slice_point(name, point, mode=None):
    """Preserve Angular endpoints and keep lengths when imposing a Slice axis."""
    if name not in SLICE_ROLES or point.mode == "Passive":
        return
    rule, axis = SLICE_ROLES[name]
    mode = mode or rule.effective_mode(point)
    if mode == "Angular":
        point.mode = mode
        return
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
