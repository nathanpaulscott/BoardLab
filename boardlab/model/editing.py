"""Apply edits to active knots, then reconcile passive spans and related views."""

from copy import deepcopy
from math import isfinite

from boardlab.model.bezier import (
    Point,
    activate_knot,
    crossings,
    locate,
    passive_runs,
    rebuild_run,
    release_runs,
    subdivide,
    unit,
)
from boardlab.model.constraints import (
    SLICE_AXES,
    align_slice_point,
    edit_handle,
    move_anchor,
    set_mode,
    slice_mode,
)
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP


def make_passive(board, key):
    """Let the adjacent active anchors define a single cubic.

    A former exact split can recover the original parent. Otherwise the new cubic
    can change shape. Reject incompatible locked coordinates or parameter order
    before assigning the passive parameters.
    """
    view, name, index = key
    if slice_mode(view, name):
        raise ValueError("Fixed Slice tangent")
    chain, i = board.chain(*key)
    lo = next((j for j in range(i - 1, -1, -1) if chain[j].mode != "Passive"), None)
    hi = next((j for j in range(i + 1, len(chain)) if chain[j].mode != "Passive"), None)
    if lo is None or hi is None:
        raise ValueError("Only interior points can be passive.")
    a, b = chain[lo], chain[hi]
    left, right = Point(a.p, outgoing=a.outgoing), Point(b.p, incoming=b.incoming)
    # Invert an exact previous subdivision, otherwise retain the two
    # surviving controls. Never use the removed knot to fit a new curve.
    mid = chain[i]
    inc, out = abs(mid.incoming or 0), abs(mid.outgoing or 0)
    if inc and out:
        t = inc / (inc + out)
        left_point = Point(a.p, outgoing=(a.outgoing or 0) / t)
        r = Point(b.p, incoming=(b.incoming or 0) / (1 - t))
        knot = subdivide(deepcopy(left_point), deepcopy(r), t)
        if (
            max(
                abs(knot.p - mid.p),
                abs(knot.incoming - mid.incoming),
                abs(knot.outgoing - mid.outgoing),
            )
            < 0.0001
        ):
            left, right = left_point, r
    params = []
    for j in range(lo + 1, hi):
        z = chain[j].p
        if view != SECTION:
            t = locate([left, right], z.real)[1]
        else:
            y_lock, z_lock = board.projection_locks(SECTION, board.names[j], index)
            # Rotate Z onto the real axis when only height is fixed, so the same
            # crossing solver can enforce either coordinate.
            factor = -1j if z_lock and not y_lock else 1
            left_point = Point(left.p * factor, outgoing=(left.outgoing or 0) * factor)
            r = Point(right.p * factor, incoming=(right.incoming or 0) * factor)
            choices = [
                (abs(pos - z * factor), u)
                for u, pos in crossings(left_point, r, (z * factor).real)
                if not (y_lock and z_lock) or abs(pos - z * factor) < 0.0001
            ]
            if choices:
                t = min(choices)[1]
            elif y_lock or z_lock:
                raise ValueError("The parent curve cannot meet the locked slice coordinate.")
            else:
                d = abs(z - left.p)
                t = d / (d + abs(z - right.p)) if d else 0.5
        if not (params[-1] if params else 0) < t < 1:
            raise ValueError("Passive points must stay in order on the parent curve.")
        params.append(t)
    a.outgoing, b.incoming = left.outgoing, right.incoming
    for j, t in enumerate(params, lo + 1):
        pt = chain[j]
        pt.mode, pt.passive_u = "Passive", t
        pt.incoming = pt.outgoing = None
    rebuild_run(chain, lo, hi)
    if view == SECTION:
        for n in board.names[lo + 1 : hi]:
            for v in board.longitudinal[n].locked_views():
                board.refresh_locked(n, v)
    else:
        if board.can_toggle(name, view):
            board.set_tangent_auto(view, name, False)
        board.sync(name, view)


def change(board, key, part, target, *, baseline=None):
    """Apply an anchor, handle or mode edit and propagate it to related curves.

    key is (view, feature name, index). target is an absolute complex position in
    the view's millimetre coordinates, or a mode name for a mode edit. baseline
    optionally supplies the Point at drag start.

    Edit the active chain first, then rebuild only passive spans whose parent
    changed. Guide edits flow to sections through sync. Section moves refresh only
    the locked projections affected by the move.
    """
    view, name, index = key
    if view != SECTION:
        board.editable_curve(name, view)
    chain, selected = board.chain(*key)
    a = chain[selected]
    if slice_mode(view, name) and part in ("mode", "anchor"):
        return
    if a.mode == "Passive":
        if part != "mode" or target == "Passive":
            return
        activate_knot(chain, selected)
    elif part == "mode" and target == "Passive":
        board.make_passive(key)
        return
    # Handle limits and tangent constraints apply between active anchors.
    runs = list(passive_runs(chain))

    def parent(lo, hi):
        """Capture the four values that determine a passive run's parent cubic."""
        return chain[lo].p, chain[lo].outgoing, chain[hi].incoming, chain[hi].p

    originals = {run: parent(*run) for run in runs}
    indices = [j for j, pt in enumerate(chain) if pt.mode != "Passive"]
    points = [chain[j] for j in indices]
    i = indices.index(selected)
    before = a.p
    handles = a.incoming, a.outgoing
    long = view != SECTION
    _edit_active(board, key, points, i, part, target, baseline)
    for (lo, hi), old in originals.items():
        if parent(lo, hi) == old:
            continue
        saved = [pt.p for pt in chain[lo + 1 : hi]]
        rebuild_run(chain, lo, hi)
        if long:
            continue
        for j, previous in enumerate(saved, lo + 1):
            # A passive section point may also sit on an editable projection. Restore
            # the owned axes before updating any slice-driven projections.
            n = board.names[j]
            y, z = board.projection_locks(SECTION, n, index)
            pt = chain[j]
            dest = complex(previous.real if y else pt.p.real, previous.imag if z else pt.p.imag)
            if abs(dest - pt.p) > 0.0001:
                release_runs(chain, j)
            pt.p = dest
            if previous.real != dest.real:
                board.refresh_locked(n, TOP)
            if previous.imag != dest.imag:
                board.refresh_locked(n, SIDE)
    if long:
        board.sync(name, view)
    else:
        # The plan fit also uses the transverse handles to estimate clearance.
        projection = board.longitudinal[name].projections.get(TOP)
        if (
            projection and projection.tangent_auto and not projection.editable
            and handles != (a.incoming, a.outgoing)
        ):
            projection.pending = True
        if a.p.real != before.real:
            board.refresh_locked(name, TOP)
        if a.p.imag != before.imag:
            board.refresh_locked(name, SIDE)


def _edit_active(board, key, points, i, part, target, baseline):
    """Apply a local change before rebuilding dependent geometry."""
    view, name, _ = key
    a = points[i]
    long = view != SECTION
    optional = board.can_toggle(name, view)
    if part == "mode":
        if optional and target != a.mode:
            board.set_tangent_auto(view, name, False)
        set_mode(points, i, target, long)
    elif not isfinite(abs(target)) or abs(target) > 1e6:
        raise ValueError("Invalid coordinates")
    elif part != "anchor":
        old_handles = (a.incoming, a.outgoing)
        if slice_mode(view, name):
            if target == a.at(part):
                return
            align_slice_point(name, a)
            axis = SLICE_AXES[name][1] * (1 if part == "outgoing" else -1)
            setattr(a, part, axis * max(0, ((target - a.p) * axis.conjugate()).real))
        else:
            edit_handle(points, i, part, target, long, baseline)
        if optional and old_handles != (a.incoming, a.outgoing):
            board.set_tangent_auto(view, name, False)
    else:
        move_anchor(board, key, points, i, target)


def paste_profile(board, source, index):
    """Map an independent snapshot into the section's local Y/Z frame.

    Scale from the bottom stringer using the ratio of half-widths for Y and
    thicknesses for Z. Keep coordinates owned by projections. If that conflicts with a
    copied passive span, release the span at the destination.
    """
    target = board.slices[index].points
    if set(source) != set(target):
        raise ValueError("Copy a section with the same point families first.")
    if source == target:
        return

    def dimensions(points):
        """Return the two scale lengths for this half-section."""
        return points[APEX].p.real, (points[DECK].p - points[BASE].p).imag

    w, h = dimensions(source)
    W, H = dimensions(target)
    if min(w, h, W, H) <= 1e-8:
        raise ValueError("Both slices need positive half-width and thickness.")

    def scale(v):
        """Apply the two axis ratios to a displacement or optional handle."""
        return None if v is None else complex(v.real * W / w, v.imag * H / h)

    constrained = []
    for name, a in source.items():
        p = target[name]
        y, z = (True, True) if name in SLICE_AXES else board.projection_locks(SECTION, name, index)
        dest = target[BASE].p + scale(a.p - source[BASE].p)
        before = p.p
        p.p = complex(p.p.real if y else dest.real, p.p.imag if z else dest.imag)
        if abs(dest - p.p) > 0.0001:
            constrained.append(board.names.index(name))
        p.passive_u = a.passive_u
        p.split_incoming, p.split_outgoing = (
            scale(a.split_incoming),
            scale(a.split_outgoing),
        )
        p.mode = a.mode
        p.direction = unit(scale(a.direction))
        p.incoming, p.outgoing = scale(a.incoming), scale(a.outgoing)
        for view, locked in ((TOP, y), (SIDE, z)):
            if not locked and (before.real != p.p.real if view == TOP else before.imag != p.p.imag):
                board.refresh_locked(name, view)
    for i in constrained:
        release_runs([target[n] for n in board.names], i)

    # Route axis corrections through normal editing so passive neighbours and
    # dependent projections follow the corrected parent handles.
    for name, (_, axis) in SLICE_AXES.items():
        point = target[name]
        for part, sign in (("incoming", -1), ("outgoing", 1)):
            arm = getattr(point, part)
            if arm is not None and arm != sign * axis * abs(arm):
                change(board, (SECTION, name, index), part, point.p + sign * axis * abs(arm))
        align_slice_point(name, point)
