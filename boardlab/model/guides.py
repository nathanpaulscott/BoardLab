"""Measured coordinates in physical millimetres, independent of board scaling."""

from math import isfinite

from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP

UPPER = "Upper"
LOWER = "Lower"
BOTH = "Both"
AXES = {TOP: "XY", SIDE: "XZ", UPPER: "YZ", LOWER: "YZ"}


def plane(key: str) -> str:
    return SECTION if key in (UPPER, LOWER, BOTH) else key


def checked(key: str, points: tuple[complex, ...]) -> tuple[complex, ...]:
    if key not in AXES:
        raise ValueError("Unknown guide surface")
    for p in points:
        if not isfinite(abs(p)) or max(abs(p.real), abs(p.imag)) > 1e6:
            raise ValueError("Invalid guide coordinate")
    return points


def boundary(board, key: str, station: int, y: float, target: str = "") -> complex | None:
    """Resolve either endpoint on the selected projection or Slice surface."""
    if key in (TOP, SIDE):
        if 0 < y < board.length or target not in board.longitudinal:
            return None
        chain = board.curve(target, key)
        return chain[0 if y <= 0 else -1].p
    if key not in (UPPER, LOWER):
        return None
    points = board.slices[station].points
    if y <= 0:
        return points[DECK if key == UPPER else BASE].p
    apex = points[APEX].p
    return apex if y >= apex.real else None
