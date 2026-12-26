"""Measured coordinates in physical millimetres, independent of board scaling."""

from math import isfinite

from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP, Slice
from boardlab.model.geometry import section_extents

UPPER = "Upper"
LOWER = "Lower"
BOTH = "Both"
FIT_TARGETS = {TOP: (APEX,), SIDE: (BASE, DECK)}
# Keep the original Side key for bottom rocker data in existing native files.
SIDE_TOP = "SideTop"
AXES = {TOP: "XY", SIDE: "XZ", SIDE_TOP: "XZ", UPPER: "YZ", LOWER: "YZ"}


def series_key(view: str, target: str) -> str:
    """Resolve a longitudinal measurement set independently of the active dialog."""
    return SIDE_TOP if view == SIDE and target == DECK else view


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
    limits = section_extents(board.slices[station])
    if y >= limits.half_width:
        return complex(limits.half_width, limits.apex_z)
    return None


def longitudinal_end(x: float, length: float) -> str | None:
    """Identify anchor X in projected millimetres, allowing unit conversion round-off."""
    if abs(x) < 1e-8:
        return "Tail"
    if abs(x - length) < 1e-8:
        return "Nose"
    return None


def at_stringer(section: Slice, key: str, point: complex) -> bool:
    """Use the same exact stringer snap for table locks and fit eligibility."""
    if key not in (UPPER, LOWER):
        return False
    anchor = section.points[DECK if key == UPPER else BASE].p
    return abs(point - anchor) < 1e-8


def outer_point(points: tuple[complex, ...], width: float) -> complex | None:
    """Allow round-off when importing mixed-unit CSV rows at the same width."""
    return next((p for p in points if width > 0 and abs(p.real - width) < 1e-8), None)


def shared_point(section: Slice) -> complex | None:
    """The two surface rows describe one observation at the widest Y."""
    width = section_extents(section).half_width
    point = outer_point(section.guides.get(UPPER, ()), width)
    return point if point in section.guides.get(LOWER, ()) else None
