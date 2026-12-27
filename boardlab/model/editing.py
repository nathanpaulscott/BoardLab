"""Apply knot edits and reconcile passive spans and related views."""

from math import isfinite

from boardlab.model.bezier import (
    activate_knot,
    passive_runs,
    rebuild_run,
    release_runs,
    slide_knot,
    unit,
)
from boardlab.model.constraints import align_slice_point, edit_handle, move_anchor, set_mode
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from boardlab.model.joins import join_knot, refresh_features
from boardlab.model.rules import SLICE_ROLES


def slide_passive(board, key, target, vertical_scale):
    """Slide a subdivision without refitting its parent or changing ownership."""
    if not board.point_rules(*key).can_slide:
        return
    chain, index = board.chain(*key)
    if slide_knot(chain, index, target, vertical_scale) and key[0] == SECTION:
        refresh_features(board, [key[1]])


def make_passive(board, key):
    """Use the removal fit, keeping the selected knot as a subdivision."""
    view, name, _ = key
    if view != SECTION:
        board.editable_curve(name, view)
    moved = join_knot(board, key, keep=True)
    if view == SECTION:
        refresh_features(board, moved)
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
    policy = board.point_rules(*key)
    if part == "mode":
        reason = policy.reason(target)
        if reason:
            raise ValueError(reason)
        if target == policy.mode:
            return
    if a.mode == "Passive":
        if part != "mode" or target == "Passive":
            return
        activate_knot(chain, selected)
        if target == "Angular":
            # Angular frees the directions. It must not lengthen a collapsed
            # handle or change the split that was just recovered.
            a.mode = target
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
    _edit_active(board, key, points, i, part, target, policy, baseline)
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
            projection
            and projection.tangent_auto
            and not projection.editable
            and handles != (a.incoming, a.outgoing)
        ):
            projection.pending = True
        if a.p.real != before.real:
            board.refresh_locked(name, TOP)
        if a.p.imag != before.imag:
            board.refresh_locked(name, SIDE)


def _edit_active(board, key, points, i, part, target, policy, baseline):
    """Apply a local change before rebuilding dependent geometry."""
    view, name, _ = key
    a = points[i]
    long = view != SECTION
    optional = board.can_toggle(name, view)
    if part == "mode":
        if policy.slice_axis is not None:
            align_slice_point(name, a, target)
            return
        if optional and target != a.mode:
            board.set_tangent_auto(view, name, False)
        set_mode(points, i, target, long)
    elif not isfinite(abs(target)) or abs(target) > 1e6:
        raise ValueError("Invalid coordinates")
    elif part != "anchor":
        old_handles = (a.incoming, a.outgoing)
        edit_handle(points, i, part, target, policy, baseline)
        if optional and old_handles != (a.incoming, a.outgoing):
            board.set_tangent_auto(view, name, False)
    else:
        move_anchor(view, points, i, target, policy.anchor)


def paste_profile(board, source, index):
    """Map an independent snapshot into the section's local Y/Z frame.

    Scale from the bottom stringer using the ratio of half-widths for Y and
    thicknesses for Z. Keep coordinates owned by projections. If that conflicts with a
    copied passive span, release the span at the destination.
    """
    target = board.slices[index].points
    if tuple(source) != tuple(target):
        raise ValueError("Both sections need the same curve names in the same order.")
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
        y, z = board.projection_locks(SECTION, name, index)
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
    for name, (rule, axis) in SLICE_ROLES.items():
        point = target[name]
        if rule.effective_mode(point) == "Angular":
            align_slice_point(name, point)
            continue
        for part, sign in (("incoming", -1), ("outgoing", 1)):
            arm = getattr(point, part)
            if arm is not None and arm != sign * axis * abs(arm):
                change(board, (SECTION, name, index), part, point.p + sign * axis * abs(arm))
        align_slice_point(name, point)
