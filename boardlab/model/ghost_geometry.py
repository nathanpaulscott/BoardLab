"""Rigid display geometry for a pitched reference board, in physical mm.

Side uses the original cubic spans. Top and plane cuts use a sampled skin,
since a rotated transverse plane generally intersects many source sections.
"""

from cmath import rect
from math import ceil, radians, sqrt

from boardlab.model.bezier import Point, cubic, value
from boardlab.model.entities import BASE, SIDE, TOP


class Pitch:
    """Positive angles raise the nose about the bottom stringer at half length."""

    def __init__(self, board, degrees):
        self.degrees = degrees
        x = board.length / 2
        self.pivot = complex(x, value(board.curve(BASE, SIDE), x))
        self.factor = rect(1, radians(degrees))
        self.side = {}
        for name in board.names:
            curve = board.curve(name, SIDE)
            self.side[name] = (
                [
                    Point(
                        self.rotate(p.p),
                        self.factor * (p.segment("incoming") or 0j),
                        self.factor * (p.segment("outgoing") or 0j),
                    )
                    for p in curve
                ]
                if degrees
                else curve
            )

    def rotate(self, xz):
        return self.pivot + (xz - self.pivot) * self.factor


def sample_rows(board):
    """Keep guide knots and refine where transverse cubic controls bend."""
    knots = {s.x for s in board.slices}
    for name in board.names:
        for v in (TOP, SIDE):
            knots.update(p.p.real for p in board.knots(name, v))
    xs = sorted(x for x in knots if 0 <= x <= board.length)

    def row(x):
        section = board.section_at(x)
        pts = [section.points[n] for n in board.names]
        return tuple(z for a, b in zip(pts, pts[1:]) for z in cubic(a, b))

    def refine(x, a, y, b, depth):
        if depth < 24 and y - x > 1e-7:
            mid = (x + y) / 2
            m = row(mid)
            if y - x > 12 or any(abs(v - (u + w) / 2) > 0.012 for u, v, w in zip(a, m, b)):
                yield from refine(x, a, mid, m, depth + 1)
                yield from refine(mid, m, y, b, depth + 1)
                return
        yield y, b

    x = xs[0]
    a = row(x)
    yield x, a
    for y in xs[1:]:
        b = row(y)
        yield from refine(x, a, y, b, 0)
        x, a = y, b


def weights(rows):
    """Use matching transverse parameters in neighbouring rows to avoid cracks."""
    for i in range(0, len(rows[0][1]), 4):
        bend = max(abs(c[j] - 2 * c[j + 1] + c[j + 2]) for _, c in rows for j in (i, i + 1))
        # Linear interpolation error bound from the cubic's second derivative.
        count = max(4, ceil(sqrt(0.75 * bend / 0.012)))
        for j in range(count):
            t = j / count
            u = 1 - t
            yield i, u**3, 3 * u * u * t, 3 * u * t * t, t**3
    yield i, 0, 0, 0, 1


class RotatedSkin:
    """Committed Top paths and a row index for fast working-X plane cuts."""

    def __init__(self, board, pitch, rows):
        self.pitch = pitch
        self.top = {}
        for i, name in enumerate(board.names):
            if board.projection(name, TOP) is not None:
                self.top[name] = [
                    Point(complex(pitch.rotate(complex(x, c[4 * i].imag)).real, c[4 * i].real))
                    for x, c in rows
                ]
        self.params = list(weights(rows))
        self.rows = []
        for x, controls in rows:
            # Store transformed X and complex YZ for each absolute cubic control.
            points = []
            for p in controls:
                xz = pitch.rotate(complex(x, p.imag))
                points.append((xz.real, complex(p.real, xz.imag)))
            xx = [p[0] for p in points]
            self.rows.append((min(xx), max(xx), points))
        self.cache = {}
        self.last_x = self.last_cut = None

    def vertices(self, index):
        """Evaluate only the rows touched by a cut, reusing them during scans."""
        if index not in self.cache:
            controls = self.rows[index][2]
            result = []
            for i, a, b, c, d in self.params:
                p, q, r, s = controls[i : i + 4]
                result.append(
                    (
                        a * p[0] + b * q[0] + c * r[0] + d * s[0],
                        a * p[1] + b * q[1] + c * r[1] + d * s[1],
                    )
                )
            if len(self.cache) >= 32:
                self.cache.pop(next(iter(self.cache)))
            self.cache[index] = result
        return self.cache[index]

    def cut(self, x):
        """Intersect the half skin and flat end faces, including folded rails."""
        if x == self.last_x:
            return self.last_cut
        segments = []

        def edge(a, b):
            return a[1] + (b[1] - a[1]) * ((x - a[0]) / (b[0] - a[0]))

        def triangle(a, b, c):
            # A half-open test assigns vertices on the plane consistently.
            if (a[0] < x) == (b[0] < x):
                if (a[0] < x) == (c[0] < x):
                    return
                a, c = c, a
            elif (a[0] < x) == (c[0] < x):
                a, b = b, a
            segments.append((edge(a, b), edge(a, c)))

        for i, (lo, hi, _) in enumerate(self.rows):
            if i in (0, len(self.rows) - 1) and lo <= x <= hi:
                # An end plane intersects the cut at constant Z. Pair crossings
                # by Y, including the centreline of the mirrored half board.
                end = self.vertices(i)
                hits = [
                    edge(a, b) for a, b in zip(end, end[1:] + end[:1]) if (a[0] < x) != (b[0] < x)
                ]
                hits.sort(key=lambda p: p.real)
                segments.extend(zip(hits[::2], hits[1::2]))
            if not i:
                continue
            low, high, _ = self.rows[i - 1]
            if min(lo, low) <= x <= max(hi, high):
                left, right = self.vertices(i - 1), self.vertices(i)
                for a, b, c, d in zip(left, left[1:], right, right[1:]):
                    triangle(a, b, c)
                    triangle(b, c, d)
        self.last_x, self.last_cut = x, segments
        return segments
