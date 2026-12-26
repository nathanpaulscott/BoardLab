"""Constrained fitting of existing Bézier chains. All coordinates and errors are mm."""

from cmath import phase, rect
from concurrent.futures import CancelledError
from copy import copy, deepcopy
from dataclasses import dataclass
from math import pi, sqrt

import numpy as np

from boardlab.model.bezier import cubic, passive_runs, rebuild_run, unit
from boardlab.model.constraints import align_slice_point, limit
from boardlab.model.entities import APEX, BASE, DECK, SECTION, TOP
from boardlab.model.fit_geometry import rebuild_at_fixed_x, update_dependents
from boardlab.model.geometry import extrema_candidates
from boardlab.model.guide_sampling import surface_points
from boardlab.model.guides import (
    BOTH,
    FIT_TARGETS,
    LOWER,
    UPPER,
    at_stringer,
    longitudinal_end,
    plane,
    series_key,
    shared_point,
)


def smoothing_weight(alpha: float) -> float:
    """Map the normalised control to the solver's curvature penalty."""
    if not 0 <= alpha <= 1:
        raise ValueError("Smoothness must be between 0 and 1.")
    return 10 ** (10 * alpha - 6) if alpha else 0.0


@dataclass(frozen=True)
class FitOptions:
    """User choices for a fit. Ownership and point constraints are model rules."""

    surface: str
    target: str
    station: int
    smoothing: float = 0.1

    @property
    def view(self):
        return plane(self.surface)

    def chain(self, board):
        if self.view == SECTION:
            return board.slices[self.station].curve
        if self.target not in FIT_TARGETS.get(self.view, ()):
            raise ValueError("Fit Top Apex or a Side stringer.")
        return board.editable_curve(self.target, self.view)

    def anchor_error(self, board) -> str:
        """Check physical measurements, independent of sorting, visibility and display units."""
        missing = []
        if self.view == SECTION:
            section = board.slices[self.station]
            for key, name in ((UPPER, DECK), (LOWER, BASE)):
                if key in self.groups():
                    if not any(at_stringer(section, key, p) for p in section.guides.get(key, ())):
                        missing.append(name)
            if shared_point(section) is None:
                missing.append("Apex")
        else:
            points = board.guides.get(series_key(self.view, self.target), ())
            ends = {longitudinal_end(p.real, board.length) for p in points}
            missing.extend(name for name in ("Tail", "Nose") if name not in ends)
        return "Missing key measurement anchors: " + ", ".join(missing) if missing else ""

    def require_anchors(self, board) -> None:
        error = self.anchor_error(board)
        if error:
            raise ValueError(error)

    def groups(self):
        return (UPPER, LOWER) if self.surface == BOTH else (self.surface,)


def controls(points):
    return np.asarray([cubic(a, b) for a, b in zip(points, points[1:])])


def evaluate(c, t):
    a, b, d, e = c.T
    u = 1 - t
    return u**3 * a + 3 * u * u * t * b + 3 * u * t * t * d + t**3 * e


def projected_errors(c, targets, top):
    """Solve X(t) in parallel. The sign is fitted ordinate minus observation."""
    x = targets.real
    if np.any(x < 0) or np.any(x > c[-1, 3].real + 1e-7):
        raise ValueError("A guide X lies outside the projected board length.")
    curves = c[np.searchsorted(c[:, 3].real, x).clip(0, len(c) - 1)]
    lo = np.zeros(len(x))
    hi = np.ones(len(x))
    for _ in range(39):
        t = (lo + hi) * 0.5
        left = evaluate(curves.real, t) < x
        lo = np.where(left, t, lo)
        hi = np.where(left, hi, t)
    t = np.where(x == curves[:, 0].real, 0, np.where(x >= curves[:, 3].real, 1, t))
    return evaluate(curves, t).imag - (abs(targets.imag) if top else targets.imag)


def nearest_errors(c, targets):
    """Find the nearest point on the specified half-profile, including folded rails.

    Seed each cubic separately and refine its closest sample with bounded Newton
    steps. Always compare with both endpoints. Chunk the search for long CSV files.
    """
    targets = abs(targets.real) + 1j * targets.imag
    grid = np.linspace(0.0, 1.0, 33)
    samples = evaluate(c, grid[:, None])
    a, b, d, e = c.T
    results = []
    for start in range(0, len(targets), 256):
        z = targets[start : start + 256, None]
        t = grid[np.argmin(abs(samples[None, :, :] - z[:, None, :]), axis=1)]
        best = evaluate(c, t) - z
        for _ in range(6):
            u = 1 - t
            r = evaluate(c, t) - z
            v = 3 * (u * u * (b - a) + 2 * u * t * (d - b) + t * t * (e - d))
            acc = 6 * (u * (d - 2 * b + a) + t * (e - 2 * d + b))
            divisor = abs(v) ** 2 + (r.conjugate() * acc).real
            t = np.clip(t - (r.conjugate() * v).real / np.maximum(divisor, 1e-10), 0, 1)
            candidate = evaluate(c, t) - z
            best = np.where(abs(candidate) < abs(best), candidate, best)
        for endpoint in (a, e):
            best = np.where(abs(endpoint - z) < abs(best), endpoint - z, best)
        results.append(best[np.arange(len(z)), np.argmin(abs(best), axis=1)])
    return np.concatenate(results)


def residuals(board, options, chain=None, *, reference=None):
    chain = options.chain(board) if chain is None else chain
    result = {}
    sets = board.slices[options.station].guides if options.view == SECTION else board.guides
    shared = None
    if options.view == SECTION:
        section = (reference or board).slices[options.station]
        shared = shared_point(section)
    for key in options.groups():
        targets = np.asarray(sets.get(series_key(key, options.target), ()), dtype=complex)
        if not targets.size:
            raise ValueError(f"Enter measurements for {key} first.")
        c = controls(surface_points(chain, board, key))
        result[key] = (
            nearest_errors(c, targets)
            if options.view == SECTION
            else projected_errors(c, targets, key == TOP)
        )
        if shared is not None and shared in sets[key]:
            index = sets[key].index(shared)
            if key == LOWER and options.surface == BOTH:
                # A single physical observation gets one vote in the objective and RMS.
                result[key] = np.delete(result[key], index)
            else:
                apex = chain[board.names.index(APEX)].p
                if abs(section.points[APEX].p.real - shared.real) < 1e-8:
                    measured = apex
                else:
                    # A folded rail can extend beyond the named Apex.
                    measured = max(
                        extrema_candidates(chain),
                        key=lambda p: (abs(p.real), -abs(p.imag - apex.imag)),
                    )
                result[key][index] = measured - shared
    return result


def statistics(errors):
    distances = abs(np.concatenate(list(errors.values())))
    return float(np.sqrt(np.mean(distances**2))), float(distances.max())


def fairness(points):
    """Changes in signed turning angle on equal arc-length samples.

    This dimensionless curvature-variation estimate is invariant to uniform scaling.
    Each surface is sampled separately to avoid smoothing across the shared Apex.
    """
    c = controls(points)
    path = evaluate(c, np.linspace(0.0, 1.0, 49)[:, None]).T.ravel()
    distance = np.r_[0, np.cumsum(abs(np.diff(path)))]
    uniform = np.interp(np.linspace(0, distance[-1], 33), distance, path)
    chords = np.diff(uniform)
    return np.diff(np.angle(chords[1:] * chords[:-1].conjugate()))


class Variables:
    """Parameterise only the permitted anchor displacements and handle edits.

    A longitudinal chain uses (X, Y) or (X, Z). Only its ordinate is adjustable.
    A section keeps every Y and any Side-driven Z. The stringers stay fixed.
    Only the selected surface's handles participate in a one-sided fit.
    """

    def __init__(self, board, options):
        self.base = options.chain(board)
        self.original = self.base
        self.section = options.view == SECTION
        self.active = [i for i, p in enumerate(self.base) if p.mode != "Passive"]
        self.runs = list(passive_runs(self.base))
        self.collapsed = {}
        self.parameters = []
        self.bounds = []
        self.initial = []
        last = len(self.base) - 1
        apex = board.names.index(APEX)
        lo = apex if options.surface == LOWER else 0
        hi = apex if options.surface == UPPER else last
        if self.section:
            # Align only the fitted surface on a detached chain.
            self.base = [copy(p) for p in self.base]
            align_slice_point(APEX, self.base[apex])
        end_slice = self.section and board.slices[options.station].x in (0, board.length)
        # A passive subdivision inherits its parent's horizontal controls. Freeze
        # those arms to keep each Y exact, and protect Side-owned heights as well.
        self.fixed_z = set()
        fixed_arms = set()
        if self.section:
            for left, right in self.runs:
                fixed_arms.update(((left, "outgoing"), (right, "incoming")))
                for j in range(left + 1, right):
                    _, owned = board.projection_locks(SECTION, board.names[j], options.station)
                    if end_slice or owned:
                        self.fixed_z.update(range(left, right + 1))
        fixed_directions = {i for i, _ in fixed_arms}
        for i in self.active:
            if not lo <= i <= hi:
                continue
            p = self.base[i]
            if self.section:
                owned = board.projection_locks(SECTION, board.names[i], options.station)[1]
                if 0 < i < last and not end_slice and not owned and i not in self.fixed_z:
                    self.add(i, "vertical", -board.length, board.length)
            else:
                lower = -p.p.imag if options.view == TOP else -board.length
                self.add(i, "vertical", lower, board.length)
            for part, allowed in (("incoming", i > lo), ("outgoing", i < hi)):
                arm = getattr(p, part)
                if not allowed or arm is None:
                    continue
                fixed = (i, part) in fixed_arms
                if fixed and not (i == apex and i not in self.fixed_z and p.mode == "Vertical"):
                    # A stringer can still tilt without shifting passive Y positions.
                    free = p.mode in ("Angular", "Horizontal", "Continuous")
                    if i in (0, last) and i not in self.fixed_z and arm and free:
                        self.add(i, part + "_z", -abs(arm), abs(arm))
                    continue
                if arm:
                    # Use the actual length multiplier. Starting every parameter
                    # at zero can collapse the initial trust region when a vertical
                    # tangent already sits on its angular bound.
                    self.add(i, part, 0.05, 3.0, initial=1.0)
                else:
                    arm = self._growth_vector(i, part)
                    if not arm:
                        continue
                    self.collapsed[i, part] = arm
                    self.add(i, part, 0.0, 3.0)
                if p.mode == "Angular":
                    self.rotation(i, part + "_angle", arm if part == "outgoing" else -arm)
            stringer = self.section and i in (0, last) and p.mode == "Horizontal"
            if (p.mode == "Continuous" or stringer) and i not in fixed_directions:
                forward = p.outgoing or -(p.incoming or 0)
                if not forward:
                    forward = self.collapsed.get((i, "outgoing")) or -self.collapsed.get(
                        (i, "incoming"), 0
                    )
                self.rotation(i, "angle", forward)
        if not self.parameters:
            raise ValueError("No adjustable controls on the selected curve or surface.")

    def _growth_vector(self, i, part):
        """Give a zero-length handle a legal direction and one-third chord scale."""
        j = self.active.index(i)
        a = self.base[self.active[max(0, j - 1)]].p
        b = self.base[self.active[min(j + 1, len(self.active) - 1)]].p
        p = self.base[i]
        outgoing = part == "outgoing"
        chord = (b if outgoing else a) - p.p
        if p.mode == "Angular":
            return chord / 3
        forward = p.outgoing or -(p.incoming or 0)
        if not forward:
            forward = {"Horizontal": 1, "Vertical": 1j, "Fixed angle": p.direction}.get(
                p.mode, b - a
            )
            alignment = (forward * (b - a).conjugate()).real if self.section else forward.real
            if alignment < 0:
                forward = -forward
        return unit(forward) * abs(chord) / (3 if outgoing else -3)

    def rotation(self, i, kind, arm):
        # Keep a common tangent inside the forward-facing half-plane. Clipping
        # individual arms after rotation could otherwise break continuity.
        if arm:
            lower, upper = -0.9, 0.9
            if not self.section:
                lower = max(lower, -pi / 2 - phase(arm))
                upper = min(upper, pi / 2 - phase(arm))
            self.add(i, kind, lower, upper)

    def add(self, i, kind, lower, upper, initial=0.0):
        if lower <= initial <= upper and upper - lower > 1e-10:
            self.initial.append(initial)
            self.parameters.append((i, kind))
            self.bounds.append((lower, upper))

    def build(self, x):
        pts = [copy(p) for p in self.base]
        changes = {}
        for (i, kind), value in zip(self.parameters, x):
            changes.setdefault(i, {})[kind] = float(value)
        for i, params in changes.items():
            p = pts[i]
            p.p += 1j * params.get("vertical", 0)
            tilted = params.get("angle") or params.get("incoming_z") or params.get("outgoing_z")
            if self.section and p.mode == "Horizontal" and tilted:
                # An inclined single arm can no longer be labelled horizontal.
                p.mode = "Continuous"
            for part in ("incoming", "outgoing"):
                v = getattr(p, part)
                angle = params.get("angle", params.get(part + "_angle", 0))
                if v:
                    vector = v * rect(params.get(part, 1.0), angle)
                    setattr(p, part, vector + 1j * params.get(part + "_z", 0))
                elif (i, part) in self.collapsed:
                    setattr(p, part, self.collapsed[i, part] * rect(params[part], angle))
        if not self.section:
            active = [pts[i] for i in self.active]
            for j, p in enumerate(active):
                for part, allowed in (("incoming", j > 0), ("outgoing", j + 1 < len(active))):
                    arm = getattr(p, part)
                    if allowed and arm and arm != getattr(self.base[self.active[j]], part):
                        setattr(p, part, limit(active, j, part, arm))
        for lo, hi in self.runs:
            if (pts[lo].p, pts[lo].outgoing, pts[hi].incoming, pts[hi].p) != (
                self.original[lo].p,
                self.original[lo].outgoing,
                self.original[hi].incoming,
                self.original[hi].p,
            ):
                if self.section:
                    rebuild_run(pts, lo, hi)
                    # Keep the exact imported value on a fixed axis, including
                    # any rounding in the original subdivision coordinates.
                    for j in range(lo + 1, hi):
                        old, new = self.base[j].p, pts[j].p
                        pts[j].p = complex(
                            old.real,
                            old.imag if j in self.fixed_z else new.imag,
                        )
                else:
                    rebuild_at_fixed_x(pts, lo, hi)
        return pts


def install(board, options, pts):
    """Propagate a solved chain once, on an isolated board."""
    candidate = deepcopy(board)
    if options.view != SECTION:
        if candidate.can_toggle(options.target, options.view):
            if any(
                (p.incoming, p.outgoing) != (old.incoming, old.outgoing)
                for p, old in zip(pts, options.chain(board))
            ):
                candidate.set_tangent_auto(options.view, options.target, False)
        options.chain(candidate)[:] = pts
    else:
        section = candidate.slices[options.station]
        for name, p in zip(candidate.names, pts):
            section.points[name] = p
    update_dependents(board, candidate, options)
    return candidate


def fit(board, options):
    """Return a separate fitted board. No controller, widget or history mutation."""
    return solve(board, options)[0]


def solve(board, options, *, cancelled=None):
    """Return a preview and solver status, polling an optional cancellation predicate."""
    from scipy.optimize import least_squares

    if not 0 <= options.smoothing <= 10000:
        raise ValueError("Smoothness must be between 0 and 10000.")
    options.require_anchors(board)
    data = residuals(board, options)
    count = sum(map(len, data.values()))
    variables = Variables(board, options)

    def objective(x):
        if cancelled is not None and cancelled():
            raise CancelledError
        chain = variables.build(x)
        errors = residuals(board, options, chain)
        rows = []
        for key, values in errors.items():
            rows.append(values.real / sqrt(count))
            if options.view == SECTION:
                rows.append(values.imag / sqrt(count))
            if options.smoothing:
                smooth = fairness(surface_points(chain, board, key))
                rows.append(smooth * 100 * sqrt(options.smoothing / (len(errors) * len(smooth))))
        return np.concatenate(rows)

    solution = least_squares(
        objective,
        variables.initial,
        bounds=np.array(variables.bounds).T,
        max_nfev=90,
        # With only collapsed handles, let the steps grow from the active
        # bounds before testing convergence by gradient or step length.
        ftol=1e-7 if any(variables.initial) else None,
        xtol=1e-7,
    )
    if not np.all(np.isfinite(solution.x)):
        raise ValueError("The fit could not produce valid geometry.")
    return install(board, options, variables.build(solution.x)), solution.success
