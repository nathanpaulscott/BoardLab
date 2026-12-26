"""Select an algorithm independently of projection ownership and file format."""

from copy import deepcopy
from math import isfinite

from boardlab.model.entities import TOP
from boardlab.model.fitting import joined_handles
from boardlab.model.longitudinal.clearance import limit_to_half_board
from boardlab.model.longitudinal.reference import calculate_tangents


def original(board, name, view, points, *, preview=False):
    from boardlab.model.longitudinal.original import calculate

    return calculate(board, name, view, points, preview=preview)


def blending(board, name, view, points):
    from boardlab.model.longitudinal.blending import calculate

    calculate(board, name, view, points)


def solver(board, name, view, points):
    from boardlab.model.longitudinal.solver import calculate

    calculate(board, name, view, points)


# Stable preference keys. Import numerical dependencies only when needed.
METHODS = {
    "original": ("Original", original),
    "blending": ("Slice blending · 10 mm", blending),
    "solver": ("Superset solver (best but slower)", solver),
}


def join_automatic(board, name, view, left, mid, right):
    """Keep the pre-deletion shape locally, respecting corners and Top clearance."""
    arms = joined_handles(left, mid, right, plan=view == TOP)
    a, b = deepcopy((left, right))
    if a.mode != "Angular":
        a.outgoing = arms[0]
    if b.mode != "Angular":
        b.incoming = arms[1]
    if view == TOP:
        limit_to_half_board([a, b])
        try:
            from boardlab.model.longitudinal.fitting import check_join

            check_join(board, name, [left, mid, right], [a, b])
        except (ArithmeticError, ValueError, ImportError):
            # Keep the local least-squares join if numerical fitting is unavailable.
            pass
    return a.outgoing, b.incoming


def fit_projection(board, name, view, method, *, preview=False, warnings=None):
    """Fit an automatic projection after reconciling any missing design stations."""
    projection = board.projection(name, view)
    if not projection.tangent_auto:
        return
    if not projection.editable:
        # Recalculate can follow moving or deleting a knot while editing.
        # A locked curve must still pass through every stored slice.
        anchors = {p.p for p in projection.curve}
        if any(sample not in anchors for sample in board.samples(name, view)):
            board.refresh_locked(name, view)
            projection = board.projection(name, view)
    try:
        points = calculate(board, name, view, method, preview=preview, warnings=warnings)
    except (ArithmeticError, ValueError, ImportError) as exc:
        if method == "original":
            raise
        if warnings is not None:
            warnings.append(f"{name} {view} used Original ({exc})")
        points = calculate(board, name, view, "original", warnings=warnings)
    projection.curve[:] = points
    projection.pending = preview


def calculate(board, name, view, method, *, preview=False, warnings=None):
    """Fit one automatic projection on detached knots, retaining angular joins."""
    source = board.curve(name, view)
    points = deepcopy(source)
    if any(p.mode == "Passive" for p in points):
        return points
    calculate_tangents(board, points, view)
    for a, b in zip(source, points):
        if a.mode == "Angular":
            b.copy_tangents(a)
    if preview:
        original(board, name, view, points, preview=True)
    else:
        message = METHODS[method][1](board, name, view, points)
        if message and warnings is not None:
            warnings.append(f"{name} {view} {message}")
    for a, b in zip(source, points):
        if a.mode == "Angular":
            b.copy_tangents(a)
        if b.p != a.p or not all(isfinite(abs(v or 0)) for v in (b.incoming, b.outgoing)):
            raise ValueError("Invalid interpolated handles")
    return points
