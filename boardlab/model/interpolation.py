"""Sample the longitudinal curves and interpolate the transverse handles."""

from copy import deepcopy
from math import isfinite

from boardlab.model.bezier import Point, blend, value
from boardlab.model.entities import APEX, BASE, DECK, SIDE, TOP


def section_at(board, x):
    """Return a detached read-only preview at projected X in mm.

    Guide intersections supply anchors. Blend transverse handle offsets in
    local width/thickness units so handle lengths taper with the board.
    """
    if not isfinite(x):
        raise ValueError("Invalid section position")
    x = max(0.0, min(board.length, x))
    for section in board.slices:
        if x == section.x:
            return deepcopy(section)
    j = next(i for i, s in enumerate(board.slices) if s.x > x)
    left, right = board.slices[j - 1 : j + 1]
    t = (x - left.x) / (right.x - left.x)
    anchors = {
        n: complex(
            0 if n in (DECK, BASE) else value(board.curve(n, TOP), x),
            value(board.curve(n, SIDE), x),
        )
        for n in board.names
    }

    def size(s):
        """Return half-width and centreline thickness at a section."""
        return s.points[APEX].p.real, (s.points[DECK].p - s.points[BASE].p).imag

    w0, h0 = size(left)
    w1, h1 = size(right)
    width = anchors[APEX].real
    thickness = (anchors[DECK] - anchors[BASE]).imag

    def offset(a, b, start, end, current):
        """Blend relative offsets, falling back to raw mm near a degenerate end."""
        if min(start, end, current) < 1e-8:
            return blend(a, b, t)
        return current * blend(a / start, b / end, t)

    def handle(a, b):
        """Scale lateral and vertical handle components independently."""
        if a is None and b is None:
            return None
        a, b = a or 0j, b or 0j
        return complex(
            offset(a.real, b.real, w0, w1, width),
            offset(a.imag, b.imag, h0, h1, thickness),
        )

    points = {}
    for n in board.names:
        a, b = left.points[n], right.points[n]
        points[n] = Point(
            anchors[n],
            handle(a.segment("incoming"), b.segment("incoming")),
            handle(a.segment("outgoing"), b.segment("outgoing")),
        )
        pt = points[n]
        if a.mode == b.mode and a.mode in (
            "Vertical",
            "Horizontal",
            "Angular",
        ):
            pt.mode = a.mode
            pt.direction = a.direction
        elif (
            pt.incoming and pt.outgoing and abs((pt.incoming.conjugate() * pt.outgoing).imag) > 1e-7
        ):
            pt.mode = "Angular"
    return board.make_slice(x, points)
