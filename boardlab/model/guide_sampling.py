"""Sample the working curve for a new measurement, in projected millimetres."""

from boardlab.model.bezier import crossings, value
from boardlab.model.entities import APEX, SIDE, TOP
from boardlab.model.geometry import extrema_candidates
from boardlab.model.guides import LOWER, UPPER


def surface_points(chain, board, key):
    """Select one transverse surface or the entire longitudinal projection."""
    if key == UPPER:
        return chain[: board.names.index(APEX) + 1]
    if key == LOWER:
        return chain[board.names.index(APEX) :]
    return chain


def maximum(board, key, station):
    """Return projected board length or the selected half-profile's widest Y."""
    if key in (TOP, SIDE):
        return board.length
    return max(
        p.real for p in extrema_candidates(surface_points(board.slices[station].curve, board, key))
    )


def ordinate(board, key, target, station, first):
    """Use the outermost Z on the requested surface, including tangent contacts."""
    if key in (TOP, SIDE):
        if not target or not 0 <= first <= board.length:
            return None
        return value(board.editable_curve(target, key), first)
    points = surface_points(board.slices[station].curve, board, key)
    y = abs(first)
    # Crossings excludes endpoints. Include extrema explicitly for vertical
    # spans, folded rails and a line just touching the widest point.
    heights = [p.imag for p in extrema_candidates(points) if abs(p.real - y) < 1e-9]
    for a, b in zip(points, points[1:]):
        heights.extend(p.imag for _, p in crossings(a, b, y))
    return (max if key == UPPER else min)(heights, default=None)
