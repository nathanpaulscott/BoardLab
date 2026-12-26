"""Curvature solve on the union of the target and reference knot positions."""

import numpy as np
from scipy.optimize import least_squares

from boardlab.model.bezier import LongitudinalPoint
from boardlab.model.longitudinal.fitting import Handles, fit_handles
from boardlab.model.longitudinal.frame import Frame, ordinates, positions, spans
from boardlab.model.longitudinal.reference import calculate_tangents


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


def calculate(board, name, view, points):
    frame = Frame(board, name, view, points)
    g = frame.grid()
    h = np.diff(g)[:, None]
    real = np.searchsorted(g, frame.x)
    extra = np.flatnonzero(~np.isin(g, frame.x))
    initial = frame.linear(g)
    initial[real] = frame.y
    grid = [LongitudinalPoint(complex(x, y)) for x, y in zip(g, initial)]
    calculate_tangents(board, grid, view)
    for pt in grid:
        pt.mode = "Continuous"
    for i, source in zip(real, points):
        if source.mode == "Angular":
            pt = grid[i]
            pt.copy_tangents(source)
            # Restrict the fixed arms to the shorter computational intervals.
            for side, j in (("incoming", i - 1), ("outgoing", i)):
                if 0 <= j < len(h):
                    arms = spans(points, g[j : j + 2])[0]
                    setattr(pt, side, arms[int(side == "incoming")])
    layout = Handles(grid)
    free = layout.movables
    if not free.any():
        return
    nodes, weights = np.polynomial.legendre.leggauss(24)
    fraction = np.broadcast_to((nodes + 1) / 2, (len(h), len(nodes)))

    def reference(curve):
        if curve is None:
            return 0.0, 0.0
        arms = spans(curve, g) * np.array([1, -1])
        return geometry(ordinates(curve, g), arms.real, arms.imag, h, fraction)

    bottom, kb = reference(frame.lower)
    top, kt = reference(frame.upper)
    # Compare displacements induced by curvature over the original spans.
    # A reference subdivision must not independently change the span weight.
    parent = np.diff(frame.x)[np.searchsorted(frame.x, g[:-1] + h[:, 0] / 2) - 1]
    scale = np.sqrt(h * weights / board.length) * parent[:, None] ** 2

    def unpack(z):
        y = initial.astype(z.dtype)
        y[extra] = z[: len(extra)]
        dx, dy, _ = layout.vectors(z[len(extra) :])
        return y, dx, dy

    def residual(z):
        y, dx, dy = unpack(z)
        height, k = geometry(y, dx, dy, h, fraction)
        lower = np.abs(height - bottom)
        upper = np.abs(top - height)
        w = lower / np.maximum(lower + upper, 1e-10)
        if frame.plan:
            # The outline's varying curvature is the target. The centerline is straight.
            return (scale * (k - w * kt)).ravel()
        return np.concatenate(
            [scale * np.sqrt(1 - w) * (k - kb), scale * np.sqrt(w) * (k - kt)]
        ).ravel()

    limits = np.full(len(extra), np.inf)
    fit = least_squares(
        residual,
        np.r_[initial[extra], layout.initial[free]],
        bounds=(np.r_[-limits, layout.low[free]], np.r_[limits, layout.high[free]]),
        x_scale="jac",
        ftol=1e-7,
        max_nfev=100,
    )
    if not fit.success:
        raise ValueError("The curvature solve did not converge")
    y, dx, dy = unpack(fit.x)
    target, _ = geometry(y, dx, dy, h, fraction)
    x = (g[:-1, None] + h * fraction).ravel()
    fit_handles(frame, points, x, target.ravel())
