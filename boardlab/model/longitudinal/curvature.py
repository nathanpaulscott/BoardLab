"""Quadrature of the Superset curvature objective in projected millimetres."""

from functools import lru_cache

import numpy as np

from boardlab.model.longitudinal.frame import ordinates, positions, spans

# Compare the weighted RMS curvature error on each interval. Smaller changes
# are quadrature noise for the purpose of deciding whether to run another fit.
RELATIVE_TOLERANCE = 0.05


@lru_cache(maxsize=3)
def _rule(order):
    return np.polynomial.legendre.leggauss(order)


def quadrature(order, focus):
    """Concentrate nodes near either end of the flagged spans.

    The cosine change of variables includes its Jacobian so the objective
    still integrates over physical X, with no extra weight at a join.
    """
    nodes, weights = _rule(order)
    u = (nodes + 1) / 2
    near = (1 - np.cos(np.pi * u)) / 2
    jacobian = np.pi / 2 * np.sin(np.pi * u)
    mask = focus[:, None]
    return np.where(mask, near, u), np.where(mask, weights * jacobian, weights)


def geometry(y, dx, dy, h, fraction):
    """Width/height and signed geometric curvature at fixed physical X."""
    left, right = dx.T[:, :, None]
    a, b = dy.T[:, :, None]
    t, speed = positions(left / h, right / h, fraction)
    s = 1 - t
    delta = np.diff(y)[:, None]
    z = y[:-1, None] + delta * t * t * (3 - 2 * t) + 3 * s * t * (s * a - t * b)
    vx = speed * h
    vy = 3 * (s * s * a + 2 * t * s * (delta - a - b) + t * t * b)
    ax = 6 * (s * (h - right - 2 * left) + t * (2 * right + left - h))
    ay = 6 * (s * (delta - b - 2 * a) + t * (2 * b + a - delta))
    return z, (vx * ay - vy * ax) / (vx * vx + vy * vy) ** 1.5


def on_grid(curve, grid):
    """Represent an existing curve on the union grid without refitting it."""
    arms = spans(curve, grid) * np.array([1, -1])
    return ordinates(curve, grid), arms.real, arms.imag


class Curvature:
    """Cache the reference curvatures and weights for a single sampling rule."""

    def __init__(self, frame, grid, length, order, focus):
        self.plan = frame.plan
        self.h = np.diff(grid)[:, None]
        self.fraction, weights = quadrature(order, focus)

        def reference(curve):
            if curve is None:
                return 0.0, 0.0
            return geometry(*on_grid(curve, grid), self.h, self.fraction)

        self.bottom, self.kb = reference(frame.lower)
        self.top, self.kt = reference(frame.upper)
        # Subdividing a reference must not change the original span weight.
        mid = grid[:-1] + self.h[:, 0] / 2
        parent = np.diff(frame.x)[np.searchsorted(frame.x, mid) - 1]
        self.scale = np.sqrt(self.h * weights / length) * parent[:, None] ** 2

    def residual(self, shape):
        height, k = geometry(*shape, self.h, self.fraction)
        lower = np.abs(height - self.bottom)
        upper = np.abs(self.top - height)
        w = lower / np.maximum(lower + upper, 1e-10)
        if self.plan:
            return self.scale * (k - w * self.kt)
        return np.concatenate(
            [self.scale * np.sqrt(1 - w) * (k - self.kb), self.scale * np.sqrt(w) * (k - self.kt)]
        )

    def errors(self, shape):
        """Norm per interval, combining both reference terms in Side."""
        terms = self.residual(shape).reshape(-1, len(self.h), self.fraction.shape[1])
        errors = np.linalg.norm(terms, axis=(0, 2))
        if not np.isfinite(errors).all():
            raise ValueError("Invalid curvature estimate")
        return errors


def unresolved(sample, audit, length):
    """Compare interval errors against both local and projection-wide scales.

    A tiny contribution (e.g. beside a clearance-constrained knot) can have
    a large fractional change without affecting the objective appreciably.
    Use the RMS contribution across spans as a floor, plus roundoff for
    exact matches. All quantities scale with board length.
    """
    magnitude = np.maximum(sample, audit)
    rms = np.linalg.norm(magnitude) / np.sqrt(magnitude.size)
    tolerance = RELATIVE_TOLERANCE * np.maximum(magnitude, rms)
    return np.abs(sample - audit) > tolerance + np.sqrt(np.finfo(float).eps) * length
