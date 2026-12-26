"""Propagate a fitted chain while retaining control point modes.

Ordinary direct edits may release a passive run into independent controls.
A fit must instead retain the subdivision or reject an incompatible candidate.
All operations below act on the detached preview.
"""

from boardlab.model.bezier import Point, crossings, locate, passive_runs, rebuild_run, value
from boardlab.model.constraints import limit, set_mode
from boardlab.model.entities import SECTION, SIDE, TOP


def _parent(points, lo, hi, factor=1):
    """Get the unsplit cubic, optionally rotating height onto the real axis."""
    a, b = points[lo], points[hi]
    return (
        Point(a.p * factor, outgoing=(a.outgoing or 0) * factor),
        Point(b.p * factor, incoming=(b.incoming or 0) * factor),
    )


def rebuild_at_fixed_x(points, lo, hi):
    """Recompute passive parameters on a changed longitudinal parent at the same X."""
    parent = _parent(points, lo, hi)
    interior = points[lo + 1 : hi]
    xs = [p.p.real for p in interior]
    for p, x in zip(interior, xs):
        p.passive_u = locate(parent, x)[1]
    rebuild_run(points, lo, hi)
    # Bisection and subdivision round differently. Exact X is used for slice links.
    for p, x in zip(interior, xs):
        p.p = complex(x, p.p.imag)


def _rebuild_section(board, index, points, lo, hi, view):
    """Retain passive slice points, including any axes owned by other projections."""
    saved = {}
    for j in range(lo + 1, hi):
        y, z = board.projection_locks(SECTION, board.names[j], index)
        saved[j] = points[j].p, points[j].passive_u, y, z
    rebuild_run(points, lo, hi)

    # A passive point can slide along its parent if its old parameter no longer
    # reaches an owned axis. Pick the closest branch of a folded section.
    conflict = "A passive slice point cannot meet its projection locks on this fit."
    moved = False
    for j, (required, u, y, z) in saved.items():
        p = points[j]
        delta = p.p - required
        if (not y or abs(delta.real) < 0.0001) and (not z or abs(delta.imag) < 0.0001):
            continue
        factor = 1 if y else -1j
        parent = _parent(points, lo, hi, factor)
        choices = [
            u
            for u, position in crossings(*parent, (required * factor).real)
            if not (y and z) or abs(position - required) < 0.0001
        ]
        if not choices:
            raise ValueError(conflict)
        p.passive_u = min(choices, key=lambda t: abs(t - u))
        moved = True
    if moved:
        params = [p.passive_u for p in points[lo + 1 : hi]]
        if any(a >= b for a, b in zip(params, params[1:])):
            raise ValueError(conflict)
        rebuild_run(points, lo, hi)
    for j, (required, u, y, z) in saved.items():
        p = points[j]
        # At the same parameter the other axis cannot have changed. Keep its
        # exact source value, which may be rounded in an imported S3DX.
        if u == p.passive_u:
            y, z = y or view == SIDE, z or view == TOP
        p.p = complex(required.real if y else p.p.real, required.imag if z else p.p.imag)


def _sample_projection(board, options):
    """Transfer only the fitted axis to all sections and retain passive parents."""
    chain = options.chain(board)
    target = board.names.index(options.target)
    for i, section in enumerate(board.slices):
        p = section.points[options.target]
        ordinate = value(chain, section.x)
        dest = complex(ordinate, p.p.imag) if options.view == TOP else complex(p.p.real, ordinate)
        if dest == p.p:
            continue
        p.p = dest
        points = section.curve
        for lo, hi in passive_runs(points):
            if lo <= target <= hi:
                _rebuild_section(board, i, points, lo, hi, options.view)


def _refresh_locked(original, candidate, name, view):
    """Use the usual reference calculation without changing existing point types."""
    before = original.curve(name, view)
    candidate.refresh_locked(name, view)
    after = candidate.curve(name, view)
    after[0].p, after[-1].p = before[0].p, before[-1].p
    indices = {p.p.real: i for i, p in enumerate(after)}
    for old in before:
        i = indices[old.p.real]
        p = after[i]
        if old.split_incoming is not None or old.split_outgoing is not None:
            # Keep both arms, including the opposite arm of a continuous parent.
            # The reference refresh used shorter split handles for these knots.
            p.copy_tangents(old)
        elif old.mode != p.mode:
            if old.mode == "Angular":
                p.mode = old.mode
            elif old.mode == "Continuous":
                set_mode(after, i, old.mode, True)
            else:
                p.copy_tangents(old)
                for part in ("incoming", "outgoing"):
                    arm = getattr(p, part)
                    if arm:
                        setattr(p, part, limit(after, i, part, arm))

    # A locked projection can itself contain passive knots. Reuse its actual
    # parent arms rather than the shorter split controls used for rendering.
    samples = {p.real: p.imag for p in candidate.samples(name, view)}
    for left, right in passive_runs(before):
        lo, hi = indices[before[left].p.real], indices[before[right].p.real]
        if hi - lo != right - left:
            raise ValueError("A new slice knot would split a passive projection on this fit.")
        rebuild_at_fixed_x(after, lo, hi)
        for p in after[lo + 1 : hi]:
            if p.p.real in samples and abs(p.p.imag - samples[p.p.real]) > 0.0001:
                raise ValueError("A passive projection cannot meet its slice on this fit.")


def update_dependents(original, candidate, options):
    """Apply fitted ordinates, then refresh each affected slice-driven view once."""
    reference = None
    if options.view != SECTION:
        _sample_projection(candidate, options)
        if not candidate.can_toggle(options.target, options.view):
            reference = options.view
    for name, feature in candidate.longitudinal.items():
        for view in feature.locked_views():
            follows_reference = view == reference and feature.projections[view].tangent_auto
            if follows_reference or original.samples(name, view) != candidate.samples(name, view):
                _refresh_locked(original, candidate, name, view)
