"""Work in projected X and a local reference frame, always in millimetres."""

import numpy as np

from boardlab.model.bezier import reference_span, value
from boardlab.model.entities import APEX, BASE, DECK, TOP

# Margin in mm between finite clearance samples.
CLEARANCE_MARGIN = 0.01


def ordinates(curve, x):
    if curve is None:
        return np.zeros_like(x)
    return np.array([value(curve, float(u)) for u in x])


class Frame:
    """A centerline and outline in Top, or the two stringers in Side."""

    def __init__(self, board, name, view, points):
        self.plan = view == TOP
        self.upper = board.curve(APEX if self.plan else DECK, view)
        self.lower = None if self.plan else board.curve(BASE, view)
        self.x = np.array([p.p.real for p in points], dtype=float)
        self.y = np.array([p.p.imag for p in points])
        lo, size = self.at(self.x)
        valid = size > 1e-8
        if not valid.any() or np.any(np.diff(self.x) <= 0):
            raise ValueError("Degenerate reference frame")
        # A closed tip has no measurable proportion. Extend its neighbour.
        self.q = np.interp(self.x, self.x[valid], (self.y - lo)[valid] / size[valid])
        self.stations = np.array([s.x for s in board.slices])
        if self.plan:
            self.offsets = []
            for side in ("incoming", "outgoing"):
                fractions = []
                for s in board.slices:
                    width = s.points[APEX].p.real
                    arm = s.points[name].segment(side) or 0j
                    fractions.append(arm.real / width if width > 1e-8 else 0.0)
                self.offsets.append(fractions)
            # A folded section can put a prescribed anchor (or one of its
            # transverse controls) beyond Apex. Carry only that unavoidable
            # excess into adjoining spans. Forcing the original ceiling beside
            # such a knot drives the fit sharply back towards the stringer.
            self.excess = np.maximum(0, self.y - self._clearance(self.x, size) + CLEARANCE_MARGIN)

    def at(self, x):
        low = ordinates(self.lower, x)
        return low, ordinates(self.upper, x) - low

    def _clearance(self, x, width):
        room = np.zeros_like(x)
        for fraction in self.offsets:
            room = np.maximum(room, np.interp(x, self.stations, fraction))
        return width * (1 - room)

    def ceiling(self, x):
        """Reserve transverse handle space without contradicting the knots."""
        limit = self._clearance(x, ordinates(self.upper, x))
        return np.maximum(CLEARANCE_MARGIN, limit + np.interp(x, self.x, self.excess))

    def grid(self):
        refs = [self.upper] if self.plan else [self.lower, self.upper]
        return np.union1d(self.x, [p.p.real for curve in refs for p in curve])

    def linear(self, x):
        low, size = self.at(x)
        return low + size * np.interp(x, self.x, self.q)


def spans(curve, x):
    return np.array([reference_span(curve, left, right) for left, right in zip(x, x[1:])])


def positions(left, right, u):
    """Invert monotone cubic X by safeguarded Newton steps for whole arrays."""
    t = u.copy()
    low, high = np.zeros_like(u), np.ones_like(u)
    for _ in range(36):
        s = 1 - t
        derivative = 3 * (s * s * left + 2 * s * t * (1 - left - right) + t * t * right)
        error = t * t * (3 - 2 * t) + 3 * s * t * (s * left - t * right) - u
        if np.max(np.abs(error)) < 1e-12:
            return t, derivative
        low = np.where(error.real < 0, t.real, low)
        high = np.where(error.real > 0, t.real, high)
        candidate = t - error / derivative
        inside = (candidate.real >= low) & (candidate.real <= high)
        t = np.where(inside, candidate, (low + high) / 2)
    raise ValueError("Cannot invert longitudinal span")
