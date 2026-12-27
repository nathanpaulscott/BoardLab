"""Fit the surviving knot handles together at fixed physical abscissas."""

import numpy as np
from scipy.optimize import least_squares

from boardlab.model.entities import TOP
from boardlab.model.longitudinal.clearance import limit_to_half_board
from boardlab.model.longitudinal.frame import CLEARANCE_MARGIN, Frame, ordinates, positions


class Handles:
    """One slope per join and independent, bounded horizontal arm lengths.

    A vertical arm is represented by its vertical displacement instead. Each
    component is normalised by its span. Fixed handles never enter the solve.
    """

    def __init__(self, points):
        self.h = np.diff([p.p.real for p in points])
        self.n = len(points)
        arms = np.array(
            [[a.outgoing or 0j, -(b.incoming or 0j)] for a, b in zip(points, points[1:])]
        )
        vertical = np.abs(arms.real) < 1e-10
        self.vertical = vertical
        self.fixed = np.array([p.mode == "Angular" for p in points])
        shared = np.column_stack((self.fixed[:-1], self.fixed[1:]))
        self.movables = np.r_[~self.fixed, ~shared.ravel()]
        lengths = np.where(vertical, arms.imag, arms.real) / self.h[:, None]
        slopes = np.divide(arms.imag, arms.real, out=np.zeros_like(lengths), where=~vertical)
        self.initial = np.r_[slopes[:-1, 0], slopes[-1, :], lengths.ravel()]
        self.constant = arms
        # A vertical knot has no independent slope.
        self.movables[: self.n] &= ~np.r_[vertical[:, 0], vertical[-1, 1]]
        self.low = np.r_[np.full(self.n, -np.inf), np.where(vertical, -np.inf, 0.025).ravel()]
        self.high = np.r_[np.full(self.n, np.inf), np.where(vertical, np.inf, 0.975).ravel()]
        self.initial = np.clip(self.initial, self.low, self.high)

    def restart(self, intervals):
        """Seed selected spans as cubic Hermite segments, linear in X.

        One-third spacing gives constant X speed. Preserve vertical arms
        and fixed handles, which cannot use this parameterisation.
        """
        seed = self.initial.copy()
        lengths = seed[self.n :].reshape(-1, 2)
        movable = self.movables[self.n :].reshape(-1, 2)
        lengths[intervals[:, None] & movable & ~self.vertical] = 1 / 3
        return seed

    def vectors(self, params):
        full = self.initial.astype(params.dtype)
        full[self.movables] = params
        m = full[: self.n]
        slopes = np.column_stack((m[:-1], m[1:]))
        length = full[self.n :].reshape(-1, 2) * self.h[:, None]
        dx = np.where(self.vertical, 0, length)
        dy = np.where(self.vertical, length, dx * slopes)
        mask = self.movables[self.n :].reshape(-1, 2)
        dx = np.where(mask, dx, self.constant.real)
        dy = np.where(mask, dy, self.constant.imag)
        return dx, dy, slopes

    def apply(self, points, params):
        dx, dy, _ = self.vectors(params)
        for i, (left, right) in enumerate(dx + 1j * dy):
            if not self.fixed[i]:
                points[i].outgoing = complex(left)
            if not self.fixed[i + 1]:
                points[i + 1].incoming = complex(-right)


def clearance_grid(frame, preview=False):
    """Include close samples at both ends, even on long spans."""
    count = 20 if preview else 96
    t = (1 - np.cos(np.arange(1, count) * np.pi / count)) / 2
    return (frame.x[:-1, None] + np.diff(frame.x)[:, None] * t).ravel()


def check_join(board, name, source, joined):
    """Refit just the two facing arms if the local join exceeds the outline."""
    frame = Frame(board, name, TOP, joined)
    x = clearance_grid(frame)
    ceiling = frame.ceiling(x) - CLEARANCE_MARGIN
    before = ordinates(joined, x) - ceiling
    if before.max() <= 0:
        return
    saved = joined[0].outgoing, joined[1].incoming
    fit_handles(frame, joined, x, ordinates(source, x), keep_slopes=True)
    if (ordinates(joined, x) - ceiling).max() >= before.max():
        joined[0].outgoing, joined[1].incoming = saved


def fit_handles(frame, points, x, target, *, preview=False, keep_slopes=False):
    """Reduce the target in one fit, without successively deleting knots."""
    layout = Handles(points)
    free = layout.movables
    if keep_slopes:
        # Neither adjoining span may change during local slice removal.
        free[: layout.n] = False
    if not free.any():
        return
    observations = len(x)
    if frame.plan:
        # Test clearance independently of virtual-slice spacing, especially
        # close to a real station where no 10 mm sample may see a protrusion.
        check = clearance_grid(frame, preview)
        x = np.r_[x, check]
        target = np.r_[target, np.zeros(check.size)]
    j = np.searchsorted(frame.x, x) - 1
    h = layout.h[j]
    xi = (x - frame.x[j]) / h
    delta = np.diff(frame.y)[j]
    weights = np.sqrt(h / np.bincount(j[:observations])[j])
    weights[observations:] = 0
    rows = np.arange(len(j))
    n = layout.n
    ceiling = frame.ceiling(x) if frame.plan else None

    def evaluate(params):
        dx, dy, slopes = layout.vectors(params)
        left, right = dx[j].T / h
        t, speed = positions(left, right, xi)
        s = 1 - t
        a, b = 3 * t * s * s, 3 * s * t * t
        lz, rz = dy[j].T
        predicted = frame.y[j] + delta * t * t * (3 - 2 * t) + a * lz - b * rz
        # Differentiate at fixed X, including the change in the cubic parameter.
        dz = 3 * (s * s * lz + 2 * s * t * (delta - lz - rz) + t * t * rz)
        slope = dz / (speed * h)
        mat = np.zeros((len(j), len(free)))
        mat[rows, j] = a * dx[j, 0]
        mat[rows, j + 1] = -b * dx[j, 1]
        direction = np.where(layout.vertical[j], 1, slopes[j] - slope[:, None])
        mat[rows, n + 2 * j] = a * h * direction[:, 0]
        mat[rows, n + 2 * j + 1] = -b * h * direction[:, 1]
        mat = mat[:, free]
        residual = (predicted - target) * weights
        jac = mat * weights[:, None]
        if ceiling is not None:
            # Signed distance to the allowed half-width interval at fixed X.
            excess = np.maximum(0, predicted - ceiling + CLEARANCE_MARGIN)
            excess += np.minimum(0, predicted)
            residual = np.r_[residual, 30 * excess]
            jac = np.vstack([jac, 30 * mat * (excess != 0)[:, None]])
        return residual, jac

    last = result = None

    def cached(z):
        nonlocal last, result
        if last is None or not np.array_equal(z, last):
            last, result = z.copy(), evaluate(z)
        return result

    fit = least_squares(
        lambda z: cached(z)[0],
        layout.initial[free],
        jac=lambda z: cached(z)[1],
        bounds=(layout.low[free], layout.high[free]),
        x_scale="jac",
        ftol=1e-7,
        max_nfev=8 if preview else 300,
    )
    # The drag preview may use the best iterate at the evaluation limit.
    # Committed geometry always requires a converged fit.
    if not fit.success and not (preview and fit.status == 0):
        raise ValueError("The handle fit did not converge")
    layout.apply(points, fit.x)
    if frame.plan:
        limit_to_half_board(points)
