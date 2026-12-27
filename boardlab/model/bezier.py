"""Planar cubic geometry. All coordinates and relative handle offsets use mm."""

from dataclasses import dataclass
from math import sqrt
from typing import NamedTuple


class Point2D(NamedTuple):
    """Horizontal and vertical coordinates in the current plane, in mm.

    Top uses (X,Y), Side (X,Z) and Slice (Y,Z). The numerical kernel keeps
    complex arithmetic so vector operations retain v0.28 rounding behaviour.
    """

    x: float
    y: float

    def __complex__(self):
        return complex(self.x, self.y)

    @classmethod
    def from_vector(cls, vector):
        """Expose a kernel position as a pair of named coordinates."""
        return cls(vector.real, vector.imag)


class BezierCurve(list):
    """Ordered ControlPoints shared by transverse and longitudinal geometry."""

    def controls(self, index):
        """Return four absolute positions defining the span after index."""
        return tuple(map(Point2D.from_vector, cubic(self[index], self[index + 1])))

    def sample_x(self, x):
        """Sample a longitudinal projection. A folded slice needs crossings instead."""
        return Point2D.from_vector(locate(self, x)[2])


@dataclass(slots=True)
class ControlPoint:
    """One Bézier anchor and the handle vectors on either side of it.

    p is an absolute position. Add incoming or outgoing to p to get a control position.
    None means the handle is absent. A zero vector is a real handle collapsed onto the
    anchor.

    mode constrains handle motion. direction supplies the axis for a constrained drag.

    A passive knot has a parameter passive_u on a larger cubic. Its active neighbours
    retain the parent handles. The split vectors describe the individual spans used for
    evaluation and drawing.
    """

    p: complex
    # Relative vectors keep the transverse handles attached through guide edits.
    incoming: complex | None = None
    outgoing: complex | None = None
    mode: str = "Continuous"
    direction: complex = 1

    # Only spans with passive knots have subdivided controls. Keep the
    # supplied precision until their parent cubic is actually edited.
    passive_u: float | None = None
    split_incoming: complex | None = None
    split_outgoing: complex | None = None

    @property
    def position(self):
        """Absolute anchor in the current view. Use Board.move_control_point to edit."""
        return Point2D.from_vector(self.p)

    def segment(self, side):
        """Return the relative handle for a rendered span, preferring its split control."""
        split = getattr(self, "split_" + side)
        return getattr(self, side) if split is None else split

    def copy_tangents(self, source):
        """Transfer relative handles and their constraints without moving the anchor."""
        self.incoming, self.outgoing = source.incoming, source.outgoing
        self.mode, self.direction = source.mode, source.direction

    def at(self, part):
        """Return an absolute edit target, or None for a hidden or absent handle."""
        if part == "anchor":
            return self.p
        v = getattr(self, part)
        return None if v is None or self.mode == "Passive" else self.p + v


@dataclass(slots=True)
class LongitudinalPoint(ControlPoint):
    """Top or Side knot that can survive deletion of a slice at the same X."""

    preserveOnSliceDeletion: bool = False


Point = ControlPoint  # Original reader and numerical routines use this spelling.


def unit(v):
    """Return a direction of length one, using positive horizontal for a zero vector."""
    return v / abs(v) if v else 1 + 0j


def cubic(a, b):
    """Return the four absolute controls from a to b, including both anchors."""
    return (
        a.p,
        a.p + (a.segment("outgoing") or 0),
        b.p + (b.segment("incoming") or 0),
        b.p,
    )


def blend(a, b, t):
    """Interpolate a scalar or vector from a to b at fraction t."""
    return a + (b - a) * t


def subdivide(a, b, t):
    """Split a cubic at parameter t and return the new interior Point.

    De Casteljau subdivision changes the two inward-facing handles in place. The caller
    must insert the returned knot between a and b. The parameter is generally different
    from the fraction of projected X.
    """
    p, q, r, s = cubic(a, b)
    u, v, w = blend(p, q, t), blend(q, r, t), blend(r, s, t)
    left_control, h = blend(u, v, t), blend(v, w, t)
    m = blend(left_control, h, t)
    a.outgoing = u - p
    b.incoming = w - s
    return type(a)(m, left_control - m, h - m)


def passive_runs(points):
    """Yield the two active endpoints of each subdivided cubic.

    The yielded pair contains indices, inclusive at both ends. Reject missing parent
    endpoints and parameters that fail to increase strictly inside (0, 1).
    """
    start = None
    previous = 0
    for i, a in enumerate(points):
        if a.mode == "Passive":
            if start is None or a.passive_u is None or not previous < a.passive_u < 1:
                raise ValueError("Invalid passive point parameter")
            previous = a.passive_u
        else:
            if previous:
                yield start, i
            start, previous = i, 0
    if previous:
        raise ValueError("Missing endpoint after passive point")


def rebuild_run(points, lo, hi):
    """Subdivide the original parent at absolute u values, in order."""
    a, b = points[lo], points[hi]
    left, right = Point(a.p, outgoing=a.outgoing), Point(b.p, incoming=b.incoming)
    prev = 0
    for i in range(lo + 1, hi):
        pt = points[i]
        u = pt.passive_u
        # Each split leaves a shorter right-hand cubic. Convert the next parent
        # parameter to that remainder's local interval.
        knot = subdivide(left, right, (u - prev) / (1 - prev))
        points[i - 1].split_outgoing = left.outgoing
        pt.p, pt.split_incoming = knot.p, knot.incoming
        left, prev = knot, u
    points[hi - 1].split_outgoing = left.outgoing
    b.split_incoming = right.incoming


def _distance_turns(p, q, r, s, target, vertical_scale):
    """Find interior turning points of squared display distance to a cubic."""

    def dot(x, y):
        return x.real * y.real + vertical_scale**2 * x.imag * y.imag

    # The derivative has the sign of (B - target) dot B'. Multiplying
    # the cubic and quadratic Bernstein bases gives these quintic controls.
    u, v, w = q - p, r - q, s - r
    p, q, r, s = p - target, q - target, r - target, s - target
    controls = (
        dot(p, u),
        (2 * dot(p, v) + 3 * dot(q, u)) / 5,
        (dot(p, w) + 6 * dot(q, v) + 3 * dot(r, u)) / 10,
        (3 * dot(q, w) + 6 * dot(r, v) + dot(s, u)) / 10,
        (3 * dot(r, w) + 2 * dot(s, v)) / 5,
        dot(s, w),
    )
    spans = [(0.0, 1.0, controls)]
    while spans:
        lo, hi, controls = spans.pop()
        # Bernstein weights are nonnegative. Only spans with both signs
        # can contain an interior extremum, even on a tightly folded rail.
        if not min(controls) < 0 < max(controls):
            continue
        mid = (lo + hi) / 2
        if hi - lo < 1e-14:
            yield mid
            continue
        # De Casteljau subdivision at the midpoint. A root exactly on the
        # split becomes an endpoint and could be skipped on both halves.
        a, b, c, d, e, f = controls
        ab, bc, cd, de, ef = (a + b) / 2, (b + c) / 2, (c + d) / 2, (d + e) / 2, (e + f) / 2
        left2, bcd, cde, right2 = (ab + bc) / 2, (bc + cd) / 2, (cd + de) / 2, (de + ef) / 2
        left3, center, right3 = (left2 + bcd) / 2, (bcd + cde) / 2, (cde + right2) / 2
        left4, right4 = (left3 + center) / 2, (center + right3) / 2
        value = (left4 + right4) / 2
        if value == 0:
            yield mid
        spans.append((lo, mid, (a, ab, left2, left3, left4, value)))
        spans.append((mid, hi, (value, right4, right3, right2, ef, f)))


def slide_knot(points, index, target, vertical_scale):
    """Project a drag onto the parent cubic between the two immediate neighbours."""
    lo, hi = next((i, j) for i, j in passive_runs(points) if i < index < j)
    a, b = points[lo], points[hi]
    left, knot, right = points[index - 1 : index + 2]
    start = left.passive_u if index - 1 > lo else 0.0
    end = right.passive_u if index + 1 < hi else 1.0
    # Keep a small gap without displacing knots imported closer than that.
    lower = min(knot.passive_u, start + 0.0001)
    upper = max(knot.passive_u, end - 0.0001)
    p, q, r, s = a.p, a.p + a.outgoing, b.p + b.incoming, b.p
    if p == q == r == s:
        return False

    def position(t):
        u = 1 - t
        return u**3 * p + 3 * u * t * (u * q + t * r) + t**3 * s

    def distance(t):
        delta = position(t) - target
        return delta.real**2 + (vertical_scale * delta.imag) ** 2

    candidates = [knot.passive_u, lower, upper]
    turns = _distance_turns(p, q, r, s, target, vertical_scale)
    candidates.extend(t for t in turns if lower < t < upper)
    t = min(candidates, key=distance)
    if abs(t - knot.passive_u) < 1e-12:
        return False

    def arm(u):
        """One third of the parent derivative, before scaling to a subspan."""
        v = 1 - u
        return v * v * (q - p) + 2 * u * v * (r - q) + u * u * (s - r)

    # Only the two adjacent spans change. Preserve imported sibling positions
    # exactly, including any coordinates owned by another projection.
    knot.passive_u, knot.p = t, position(t)
    left.split_outgoing = arm(start) * (t - start)
    knot.split_incoming = arm(t) * (start - t)
    knot.split_outgoing = arm(t) * (end - t)
    right.split_incoming = arm(end) * (t - end)
    return True


def release_runs(points, index=None):
    """Keep exact segment geometry when topology or a constraint breaks a run.

    With no index, activate every passive knot. Otherwise release runs touching the
    selected point.
    """
    for lo, hi in list(passive_runs(points)):
        if index is not None and not lo <= index <= hi:
            continue
        for i in range(lo, hi + 1):
            a = points[i]
            if i > lo:
                a.incoming, a.split_incoming = a.split_incoming, None
            if i < hi:
                a.outgoing, a.split_outgoing = a.split_outgoing, None
            if lo < i < hi:
                a.mode, a.passive_u = "Continuous", None


def activate_knot(points, index):
    """Split the parent once, retaining passive siblings on either side."""
    lo, hi = next((i, j) for i, j in passive_runs(points) if i < index < j)
    a, b, pt = points[lo], points[hi], points[index]
    u = pt.passive_u
    left, right = Point(a.p, outgoing=a.outgoing), Point(b.p, incoming=b.incoming)
    knot = subdivide(left, right, u)
    pt.mode, pt.passive_u = "Continuous", None
    pt.incoming, pt.outgoing = knot.incoming, knot.outgoing
    a.outgoing, b.incoming = left.outgoing, right.incoming
    for j in range(lo + 1, index):
        points[j].passive_u /= u
    for j in range(index + 1, hi):
        points[j].passive_u = (points[j].passive_u - u) / (1 - u)
    for i, j in ((lo, index), (index, hi)):
        if j == i + 1:
            points[i].outgoing, points[i].split_outgoing = (
                points[i].split_outgoing,
                None,
            )
            points[j].incoming, points[j].split_incoming = (
                points[j].split_incoming,
                None,
            )


def insert_knot(points, index, t):
    """Insert an active point at local parameter t on the span after index."""
    if not 0 < t < 1:
        raise ValueError("Choose a point inside a segment")
    a, b = points[index], points[index + 1]
    if a.mode != "Passive" and b.mode != "Passive":
        knot = subdivide(a, b, t)
        points.insert(index + 1, knot)
        return knot

    # Split the visible piece at file precision. Promoting the new subdivision
    # then splits the parent and renormalises the existing siblings on both sides.
    start = a.passive_u if a.mode == "Passive" else 0
    end = b.passive_u if b.mode == "Passive" else 1
    u = blend(start, end, t)
    if not start < u < end:
        raise ValueError("Too close to another passive point")
    left = type(a)(a.p, outgoing=a.split_outgoing)
    right = type(b)(b.p, incoming=b.split_incoming)
    knot = subdivide(left, right, t)
    a.split_outgoing, b.split_incoming = left.outgoing, right.incoming
    knot.split_incoming, knot.split_outgoing = knot.incoming, knot.outgoing
    knot.mode, knot.passive_u = "Passive", u
    points.insert(index + 1, knot)
    activate_knot(points, index + 1)
    return knot


def locate(points, x):
    """Return (span index, local parameter, position) for projected X in mm.

    Longitudinal spans have monotone X, so bisection can invert the cubic without a
    derivative. At a shared knot the first matching span wins. Raise ValueError outside
    the covered range. Use crossings for folded sections.
    """
    for i, (a, b) in enumerate(zip(points, points[1:])):
        if a.p.real <= x <= b.p.real:
            p, q, r, s = cubic(a, b)
            if x == p.real:
                return i, 0, p
            if x == s.real:
                return i, 1, s
            lo, hi = 0.0, 1.0
            for _ in range(48):
                t = (lo + hi) / 2
                u = 1 - t
                m = u**3 * p + 3 * u * u * t * q + 3 * u * t * t * r + t**3 * s
                if m.real < x:
                    lo = t
                else:
                    hi = t
            return i, t, m
    raise ValueError("Outside board length")


def value(points, x):
    """Sample half-width Y in Top or height Z in Side at projected X."""
    return locate(points, x)[2].imag


def crossings(a, b, y):
    """All interior intersections with a constant lateral Y, including folded rails."""
    p, q, r, s = cubic(a, b)

    def at(t):
        """Evaluate the section cubic at a trial parameter."""
        u = 1 - t
        return u**3 * p + 3 * u * u * t * q + 3 * u * t * t * r + t**3 * s

    # Split at lateral turning points before bisection. A folded span can cross the
    # same Y more than once.
    A = (-p + 3 * q - 3 * r + s).real
    B = 2 * (p - 2 * q + r).real
    C = (q - p).real
    disc = B * B - 4 * A * C
    roots = []
    if abs(A) < 1e-12:
        if abs(B) > 1e-12:
            roots = [-C / B]
    elif disc >= 0:
        roots = [(-B + sign * sqrt(disc)) / (2 * A) for sign in (-1, 1)]
    cuts = [0] + sorted(t for t in roots if 0 < t < 1) + [1]
    found = []
    for lo, hi in zip(cuts, cuts[1:]):
        fl, fh = at(lo).real - y, at(hi).real - y
        if abs(fl) < 1e-10 and abs(fh) < 1e-10:
            t = (lo + hi) / 2
        elif abs(fl) < 1e-10:
            t = lo
        elif abs(fh) < 1e-10:
            t = hi
        elif fl * fh > 0:
            continue
        else:
            for _ in range(48):
                t = (lo + hi) / 2
                if (at(t).real - y) * fl > 0:
                    lo = t
                else:
                    hi = t
        if 1e-8 < t < 1 - 1e-8 and all(abs(t - u) > 1e-8 for u in found):
            found.append(t)
            yield t, at(t)


def split_at_x(points, x):
    """Insert a knot in place at projected X and return its list index.

    Store the requested X exactly so later station lookups match.
    """
    i, t, _ = locate(points, x)
    knot = insert_knot(points, i, t)
    knot.p = complex(x, knot.p.imag)
    return i + 1


def reference_span(points, x0, x1):
    """Endpoint handles of the reference restricted to [x0,x1].

    Within a segment this is exact cubic subdivision. Across joins, use
    accumulated parameter lengths, matching speed at each smooth join.
    A corner inside the interval is approximated by the endpoint tangents.
    """
    i, t, _ = locate(points, x0)
    j, u, _ = locate(points, x1)
    if t == 1:
        i += 1
        t = 0

    def derivative(k, f):
        """Find the endpoint derivative information used to join reference spans."""
        p, q, r, s = cubic(points[k], points[k + 1])
        tangent = (1 - f) ** 2 * (q - p) + 2 * f * (1 - f) * (r - q) + f * f * (s - r)
        # A coincident first control gives zero derivative, but the initial
        # tangent direction still follows the next distinct control.
        if not tangent and f == 0:
            return ((r - p) or (s - p)) / 3
        if not tangent and f == 1:
            return ((s - q) or (s - p)) / 3
        return tangent

    if i == j:
        left = right = u - t
    else:
        duration = 1.0
        total = 1 - t
        for k in range(i + 1, j + 1):
            a = points[k]
            inc, out = a.segment("incoming"), a.segment("outgoing")
            if inc and out:
                duration *= max(0.01, min(100, abs(out) / abs(inc)))
            total += duration * (u if k == j else 1)
        left, right = total, total / duration

    def bounded(v):
        # Keep control abscissae within their span after large guide edits.
        """Bound a reference control to the requested longitudinal interval."""
        span = x1 - x0
        if v.real > span:
            v *= span / v.real
        return v

    return bounded(derivative(i, t) * left), -bounded(derivative(j, u) * right)


def slope_blend(lower, upper, f):
    # Blend slopes in physical coordinates, independent of reference handle lengths.
    """Blend two tangent slopes and their X extents separately.

    A vertical handle has no finite slope, so interpolate vectors in that case.
    """
    dx = blend(lower.real, upper.real, f)
    if lower.real and upper.real:
        return complex(dx, dx * blend(lower.imag / lower.real, upper.imag / upper.real, f))
    return blend(lower, upper, f)
