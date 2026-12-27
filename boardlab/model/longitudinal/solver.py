"""Curvature solve on the union of the target and reference knot positions."""

from copy import deepcopy

import numpy as np
from scipy.optimize import least_squares

from boardlab.model.bezier import LongitudinalPoint
from boardlab.model.longitudinal.curvature import Curvature, geometry, on_grid, unresolved
from boardlab.model.longitudinal.fitting import Handles, fit_handles
from boardlab.model.longitudinal.frame import Frame, spans
from boardlab.model.longitudinal.reference import calculate_tangents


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
    ordinary = np.zeros(len(h), dtype=bool)
    base = Curvature(frame, g, board.length, 24, ordinary)
    audit = Curvature(frame, g, board.length, 96, ~ordinary)
    limits = np.full(len(extra), np.inf)
    bounds = np.r_[-limits, layout.low[free]], np.r_[limits, layout.high[free]]

    def unpack(z):
        y = initial.copy()
        y[extra] = z[: len(extra)]
        dx, dy, _ = layout.vectors(z[len(extra) :])
        return y, dx, dy

    def solve(rule, seed):
        fit = least_squares(
            lambda z: rule.residual(unpack(z)).ravel(),
            np.r_[initial[extra], seed[free]],
            bounds=bounds,
            x_scale="jac",
            ftol=1e-7,
            max_nfev=100,
        )
        if not fit.success:
            raise ValueError("The curvature solve did not converge")
        shape = unpack(fit.x)
        # The handle reduction has its own positional weights. Keep its
        # observations independent of the curvature quadrature density.
        target, _ = geometry(*shape, h, base.fraction)
        x = (g[:-1, None] + h * base.fraction).ravel()
        result = deepcopy(points)
        fit_handles(frame, result, x, target.ravel())
        return result, shape, on_grid(result, g)

    def check(rule, solution):
        # The last fit removes the virtual knots. Either representation
        # can hide a sharp bend, so check both on the same physical spans.
        _, shape, final = solution
        errors = audit.errors(shape)
        suspect = unresolved(rule.errors(shape), errors, board.length)
        suspect |= unresolved(rule.errors(final), audit.errors(final), board.length)
        return np.linalg.norm(errors), suspect

    best = solve(base, layout.initial)
    score, suspect = check(base, best)
    if suspect.any():
        # Check convergence of the integral before changing any geometry.
        # A modest quadrature discrepancy can vanish just by sampling more.
        confirmation = Curvature(frame, g, board.length, 48, ordinary)
        _, suspect = check(confirmation, best)
        if suspect.any():
            refined = Curvature(frame, g, board.length, 48, suspect)
            candidate = solve(refined, layout.restart(suspect))
            # Rank both solutions on the independent audit grid, never by
            # raw costs from different sets of optimisation nodes.
            cost, remaining = check(confirmation, candidate)
            if remaining.any() or cost >= score:
                raise ValueError("Could not resolve the curvature near a join")
            best = candidate
    points[:] = best[0]
