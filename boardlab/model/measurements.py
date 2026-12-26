"""Convert projected X to distance on the bottom rocker and back, in mm.

Changing the X ruler changes how a distance is interpreted. All design stations and
longitudinal anchors continue to use projected X. Unit formatting is independent and
lives in units.py.
"""

from bisect import bisect_left
from functools import lru_cache

from boardlab.model.bezier import cubic
from boardlab.model.entities import BASE, SIDE

# Positive abscissae and weights of the eight-point Gauss-Legendre rule.
_RULE = (
    (0.1834346424956498, 0.3626837833783620),
    (0.5255324099163290, 0.3137066458778873),
    (0.7966664774136267, 0.2223810344533745),
    (0.9602898564975363, 0.1012285362903763),
)


class _Span:
    """One bottom-stringer cubic with a parameter from zero to one."""

    def __init__(self, controls):
        """Precompute the derivative coefficients used by repeated length evaluations."""
        self.p, self.q, self.r, self.s = controls
        self.a = 3 * (self.q - self.p)
        self.b = 6 * (self.r - self.q)
        self.c = 3 * (self.s - self.r)

    def x(self, t):
        """Evaluate the projected X coordinate at parameter t."""
        u = 1 - t
        return (
            u**3 * self.p.real
            + 3 * t * u * u * self.q.real
            + 3 * t * t * u * self.r.real
            + t**3 * self.s.real
        )

    def speed(self, t):
        """Return the magnitude of the curve derivative in mm per unit parameter."""
        u = 1 - t
        return abs(self.a * u * u + self.b * u * t + self.c * t * t)

    def integral(self, start, end):
        """Estimate arc length over a parameter interval by Gauss-Legendre quadrature."""
        mid, half = (start + end) / 2, (end - start) / 2
        return half * sum(
            w * (self.speed(mid - half * x) + self.speed(mid + half * x)) for x, w in _RULE
        )

    def intervals(self, start, end, whole, depth=0):
        """Yield (start, end, length) pieces after adaptive subdivision.

        Compare one integral with its two half-interval estimates. Bound recursion even
        if the absolute error threshold cannot be met.
        """
        mid = (start + end) / 2
        left_length, r = self.integral(start, mid), self.integral(mid, end)
        if depth >= 18 or abs(left_length + r - whole) < 1e-9:
            yield start, mid, left_length
            yield mid, end, r
        else:
            yield from self.intervals(start, mid, left_length, depth + 1)
            yield from self.intervals(mid, end, r, depth + 1)


class Stringer:
    """Arc-length index shared by rulers, coordinate fields and hit readouts."""

    def __init__(self, curves):
        """Index each integration interval by both end X and cumulative length."""
        self.xs = []
        self.lengths = []
        self.parts = []
        length = 0.0
        for controls in curves:
            span = _Span(controls)
            for start, end, size in span.intervals(0, 1, span.integral(0, 1)):
                self.parts.append((span, start, end, length))
                length += size
                self.xs.append(span.x(end))
                self.lengths.append(length)
        self.length = length

    def distance(self, x):
        # Keep the ruler continuous beyond the ends using straight extensions.
        """Convert projected X to cumulative rocker length from the tail in mm."""
        if x <= 0:
            return x
        if x >= self.xs[-1]:
            return self.length + (x - self.xs[-1])
        i = bisect_left(self.xs, x)
        if x == self.xs[i]:
            return self.lengths[i]
        span, start, hi, offset = self.parts[i]
        lo = start
        for _ in range(46):
            t = (lo + hi) / 2
            if span.x(t) < x:
                lo = t
            else:
                hi = t
        return offset + span.integral(start, (lo + hi) / 2)

    def projected(self, distance):
        """Invert a ruler reading to projected X with a bracketed Newton iteration.

        Use bisection when a Newton step would leave its interval. Beyond either end
        use the same straight extension as distance.
        """
        if distance <= 0:
            return distance
        if distance >= self.length:
            return self.xs[-1] + (distance - self.length)
        i = bisect_left(self.lengths, distance)
        if distance == self.lengths[i]:
            return self.xs[i]
        span, start, hi, offset = self.parts[i]
        lo = start
        goal = distance - offset
        t = lo + (hi - lo) * goal / (self.lengths[i] - offset)
        for _ in range(42):
            error = span.integral(start, t) - goal
            if abs(error) < 1e-9:
                break
            if error < 0:
                lo = t
            else:
                hi = t
            speed = span.speed(t)
            t = t - error / speed if speed else lo
            if not lo < t < hi:
                t = (lo + hi) / 2
        return span.x(t)


@lru_cache(maxsize=8)
def _index(curves):
    """Cache the arc-length index by immutable cubic control coordinates."""
    return Stringer(curves)


def stringer(board):
    # Immutable geometry keys work for live drags, undo and opening a new board.
    """Return the ruler for the board's current bottom-stringer geometry."""
    pts = board.curve(BASE, SIDE)
    return _index(tuple(cubic(a, b) for a, b in zip(pts, pts[1:])))
