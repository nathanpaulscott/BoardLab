"""Bottom-mounted fin hardware. Model lengths are mm and toe is in radians.

A pair has just one placement on positive Y. Reflect the complete placement
across the stringer to obtain its opposite hand. Nothing here edits a curve.
"""

import itertools
from dataclasses import dataclass, field
from math import atan, cos, isfinite, pi, sin, tan
from uuid import uuid4

from boardlab.model.bezier import crossings, value
from boardlab.model.entities import APEX, TOP


def half_width(board, x):
    """Use the design apex at the reference station for rail locking."""
    return value(board.curve(APEX, TOP), min(board.length, max(0, x)))


def underside(board, x, y):
    """Find the lowest section crossing, including exact anchors and folded rails."""
    if not 0 <= x <= board.length:
        raise ValueError("Fin placement extends past the tail or nose.")
    pts = board.section_at(x).curve
    y = abs(y)
    heights = [p.p.imag for p in pts if abs(p.p.real - y) < 1e-7]
    for a, b in itertools.pairwise(pts):
        heights.extend(p.imag for _, p in crossings(a, b, y))
    if not heights:
        raise ValueError("Fin placement extends beyond the board. Check the rail offset.")
    return min(heights)


@dataclass(frozen=True)
class FinBox:
    """One centre box or one handed pair, positioned by a fin reference point.

    offset is either the distance in from the rail or out from the stringer.
    dx and dy adjust the box centre relative to a nominal rear reference.
    Hardware cant belongs to the selected product, separate from surface tilt.
    """

    name: str
    pair: bool
    x: float
    offset: float = 0.0
    rail: bool = False
    toe: float = 0.0
    length: float = 150.0
    width: float = 32.0
    height: float = 15.5
    radius: float = 16.0
    fin_length: float = 101.6
    dx: float = -15.0
    dy: float = 0.0
    style: int = 3
    id: str = field(default_factory=lambda: uuid4().hex)
    source_index: int = field(default=-1, compare=False, repr=False)

    def lateral(self, board):
        """Resolve the current reference distance from the stringer."""
        return half_width(board, self.x) - self.offset if self.rail else self.offset

    def convergence(self, board):
        """Projected distance forward from the reference to the axis intersection."""
        return self.lateral(board) / tan(self.toe) if self.toe else None

    def centre(self, board):
        """Rotate the local footprint about the reference in plan."""
        return complex(self.x, self.lateral(board)) + complex(
            self.length / 2 + self.dx, self.dy
        ) * complex(cos(self.toe), -sin(self.toe))

    def validate(self):
        """Reject inconsistent or non-finite hardware before projection."""
        if (
            not self.name.strip()
            or not self.id
            or not all(
                map(
                    isfinite,
                    (
                        self.x,
                        self.offset,
                        self.toe,
                        self.length,
                        self.width,
                        self.height,
                        self.radius,
                        self.fin_length,
                        self.dx,
                        self.dy,
                    ),
                )
            )
        ):
            raise ValueError("Enter a name and finite dimensions.")
        if (
            min(self.length, self.width, self.height, self.fin_length) <= 0
            or not 0 <= self.radius <= min(self.width, self.length) / 2
        ):
            raise ValueError(
                "Use positive dimensions and a corner radius up to half the smaller dimension."
            )
        if (
            self.offset < 0
            or not 0 <= self.toe < pi / 2
            or (not self.pair and (self.rail or self.offset or self.dy or self.toe))
        ):
            raise ValueError("Check the offset and toe. Centre boxes must follow the stringer.")

    def overhangs(self, board):
        """Screen the rounded perimeter against the apex for a placement warning."""
        c = self.centre(board)
        axis = complex(cos(self.toe), -sin(self.toe))
        for quadrant, (a, b) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            corner = complex(
                a * (self.length / 2 - self.radius), b * (self.width / 2 - self.radius)
            )
            for i in range(5):
                angle = (quadrant + i / 4) * pi / 2
                p = c + axis * (corner + self.radius * complex(cos(angle), sin(angle)))
                if not 0 <= p.real <= board.length or abs(p.imag) > half_width(board, p.real):
                    return True
        return False

    def surface(self, board):
        """Sample underside heights and estimate longitudinal and lateral tilt.

        A rigid box uses the local tangent plane at its centre. A curved or
        channelled bottom cannot be represented exactly by a single plane.
        """
        self.validate()
        y = self.lateral(board)
        if self.pair and y <= 0:
            raise ValueError("A side pair needs a positive distance from the stringer.")
        c = self.centre(board)
        x0, y0 = c.real, c.imag
        z = underside(board, x0, y0)

        def slope(u, v):
            # A fixed 1 mm probe can miss the underside on a miniature model.
            step = min(1.0, self.width / 16, self.length / 16)
            u, v = u * step, v * step
            return atan(
                (underside(board, x0 + u, y0 + v) - underside(board, x0 - u, y0 - v)) / (2 * step)
            )

        return (
            (self.x, y, underside(board, self.x, y)),
            (x0, y0, z),
            -slope(0, 1),  # Positive Ox tilts the outward edge down.
            slope(1, 0),
        )


def starter(board, pair):
    """Editable starting values based on the Step-Up, independent of any file."""
    if pair:
        return FinBox(
            "Fin_twin",
            True,
            min(287.435, board.length * 0.25),
            35.36,
            True,
            atan(4.7625 / 101.6),
            dy=3.2,
        )
    return FinBox("Fin_center", False, min(90.68, board.length * 0.15))
