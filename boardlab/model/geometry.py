"""Calculated geometry from sampled sections, independent of XML and Qt."""

from dataclasses import dataclass
from math import copysign, cos, hypot, pi, sqrt

from boardlab.model.bezier import Point2D, cubic
from boardlab.model.entities import APEX
from boardlab.model.measurements import stringer


@dataclass(frozen=True)
class Dimensions:
    """Lengths in mm, projected area in mm², volume in mm³."""

    length: float
    developed: float
    width: float
    thickness: float
    tail_rocker: float
    nose_rocker: float
    area: float
    volume: float
    volume_bins: tuple[float, ...]  # Equal projected lengths, tail first, mm³

    @property
    def litres(self):
        """Convert the integrated board volume to litres."""
        return self.volume / 1_000_000

    @property
    def quarter_litres(self):
        """Litres per quarter of projected length, starting at the tail."""
        n = len(self.volume_bins) // 4
        return tuple(
            sum(self.volume_bins[i : i + n]) / 1e6 for i in range(0, len(self.volume_bins), n)
        )


def dimensions(board):
    """Sample 241 sections with the original export integration convention.

    Width follows designated Apex points. Thickness is measured at the
    stringer. These quantities can differ from a folded section's extrema.
    """
    areas = []
    widths = []
    heights = []
    bottom = []
    steps = 240
    dx = board.length / steps
    for i in range(steps + 1):
        s = board.section_at(dx * i)
        p = [s.points[n] for n in board.names]
        widths.append(2 * s.points[APEX].p.real)
        heights.append((p[0].p - p[-1].p).imag)
        bottom.append(p[-1].p.imag)
        area = 0
        for a, d in zip(p, p[1:]):
            A, B, C, D = cubic(a, d)
            for t, w in (
                (0.5, 8 / 18),
                (0.5 - 0.15**0.5, 5 / 18),
                (0.5 + 0.15**0.5, 5 / 18),
            ):
                u = 1 - t
                z = u**3 * A + 3 * u * u * t * B + 3 * u * t * t * C + t**3 * D
                dz = 3 * (u * u * (B - A) + 2 * u * t * (C - B) + t * t * (D - C))
                area -= 2 * w * z.real * dz.imag
        areas.append(area)

    def integrate(vals):
        """Integrate uniformly spaced samples along X by the trapezoidal rule."""
        return dx * (sum(vals) - 0.5 * (vals[0] + vals[-1]))

    dev = sum(hypot(dx, y - x) for x, y in zip(bottom, bottom[1:]))
    # Keep each trapezoid exactly once, sharing only the boundary sample.
    bins = tuple(dx * (a + b) / 2 for a, b in zip(areas, areas[1:]))
    return Dimensions(
        board.length,
        dev,
        max(widths),
        max(heights),
        bottom[0],
        bottom[-1],
        integrate(widths),
        sum(bins),
        bins,
    )


@dataclass(frozen=True)
class SectionExtents:
    """Geometric envelope of one symmetric transverse section, in mm."""

    half_width: float
    apex_z: float
    top_z: float
    bottom_z: float


def _turns(a, b, c, d):
    """Interior roots of one cubic coordinate's derivative, including linear cases."""
    # Divide the derivative by three. Its Bernstein coefficients are the
    # successive differences between adjacent controls.
    u, v, w = b - a, c - b, d - c
    A, B, C = u - 2 * v + w, 2 * (v - u), u
    if A == 0:
        if B:
            t = -C / B
            if 0 < t < 1:
                yield t
        return
    disc = B * B - 4 * A * C
    if disc < 0:
        return
    # Choose the sign that avoids subtracting nearly equal quantities.
    q = -0.5 * (B + copysign(sqrt(disc), B))
    if q:
        for t in (q / A, C / q):
            if 0 < t < 1:
                yield t


def extrema_candidates(pts):
    """Return anchors and interior coordinate extrema of a planar Bézier chain."""
    candidates = [p.p for p in pts]
    for a, b in zip(pts, pts[1:]):
        p, q, r, s = cubic(a, b)
        for axis in ("real", "imag"):
            for t in _turns(*(getattr(z, axis) for z in (p, q, r, s))):
                u = 1 - t
                candidates.append(u**3 * p + 3 * t * u * u * q + 3 * t * t * u * r + t**3 * s)
    return candidates


def section_extents(section):
    """Find actual extrema on every transverse cubic, including passive splits.

    The widest point supplies both half-width and True Apex height. For equal
    widths, favour the candidate nearest the designated Apex in height.
    """
    candidates = extrema_candidates(section.curve)
    reference = section.points[APEX].p.imag
    widest = max(candidates, key=lambda z: (abs(z.real), -abs(z.imag - reference)))
    heights = [z.imag for z in candidates]
    return SectionExtents(abs(widest.real), widest.imag, max(heights), min(heights))


@dataclass(frozen=True)
class CalculatedCurves:
    """Read-only polylines in mm. Only developed_outline uses rocker distance for X."""

    outline: tuple[Point2D, ...]
    developed_outline: tuple[Point2D, ...]
    true_apex: tuple[Point2D, ...]
    profile_top: tuple[Point2D, ...]
    profile_bottom: tuple[Point2D, ...]

    @classmethod
    def from_samples(cls, samples):
        """Transpose the shared section samples into five display paths."""
        return cls(*(tuple(column) for column in zip(*samples, strict=True)))


def curve_samples(board, intervals=400):
    """Yield the five corresponding points at each projected X, from tail to nose.

    Cluster samples at both ends and include all design slices and projection
    knots. The GUI can consume this iterator in batches between input events.
    """
    if intervals < 2:
        raise ValueError("Use at least two intervals")
    xs = {board.length * (1 - cos(pi * i / intervals)) / 2 for i in range(intervals + 1)}
    xs.update(s.x for s in board.slices)
    for feature in board.longitudinal.values():
        for projection in feature.projections.values():
            xs.update(point.p.real for point in projection.curve)
    rocker = stringer(board)
    for x in sorted(xs):
        e = section_extents(board.section_at(x))
        yield (
            Point2D(x, e.half_width),
            Point2D(rocker.distance(x), e.half_width),
            Point2D(x, e.apex_z),
            Point2D(x, e.top_z),
            Point2D(x, e.bottom_z),
        )
