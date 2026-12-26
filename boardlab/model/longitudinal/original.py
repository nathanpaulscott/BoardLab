"""Original option and drag preview: proportional width or height using PCHIP."""

from boardlab.model.bezier import value
from boardlab.model.entities import APEX, BASE, DECK, TOP
from boardlab.model.longitudinal.clearance import limit_to_half_board


def derivatives(x, y):
    """Shape-preserving cubic slopes, also usable without numerical packages."""
    h = [b - a for a, b in zip(x, x[1:])]
    d = [(b - a) / width for a, b, width in zip(y, y[1:], h)]
    if len(d) == 1:
        return [d[0], d[0]]

    def end(a, b, u, v):
        slope = ((2 * a + b) * u - a * v) / (a + b)
        if slope * u <= 0:
            return 0.0
        return 3 * u if u * v <= 0 and abs(slope) > 3 * abs(u) else slope

    result = [end(h[0], h[1], d[0], d[1])]
    for a, b, u, v in zip(h, h[1:], d, d[1:]):
        p, q = 2 * b + a, b + 2 * a
        result.append((p + q) / (p / u + q / v) if u * v > 0 else 0.0)
    result.append(end(h[-1], h[-2], d[-1], d[-2]))
    return result


def proportional_slopes(board, view, points):
    """Apply the product rule to the reference slopes at each real knot."""
    plan = view == TOP
    upper = board.curve(APEX if plan else DECK, view)
    x = [p.p.real for p in points]
    low = [0.0 if plan else value(board.curve(BASE, view), u) for u in x]
    size = [value(upper, u) - base for u, base in zip(x, low)]
    valid = [i for i, width in enumerate(size) if width > 1e-8]
    if not valid:
        return
    q = [(p.p.imag - a) / b if b > 1e-8 else 0 for p, a, b in zip(points, low, size)]
    for i, width in enumerate(size):
        if width <= 1e-8:
            # Extend adjacent proportions to closed tips, interpolate interior gaps.
            left = max((j for j in valid if j < i), default=valid[0])
            right = min((j for j in valid if j > i), default=valid[-1])
            t = 0 if left == right else (x[i] - x[left]) / (x[right] - x[left])
            q[i] = q[left] + t * (q[right] - q[left])
    for point, width, slope in zip(points, size, derivatives(x, q)):
        if point.mode != "Angular":
            for side in ("incoming", "outgoing"):
                arm = getattr(point, side)
                if arm is not None:
                    setattr(point, side, arm + 1j * width * slope * arm.real)


def calculate(board, name, view, points, *, preview=False):
    if view != TOP:
        proportional_slopes(board, view, points)
        return
    try:
        import numpy as np
        from scipy.interpolate import PchipInterpolator

        from boardlab.model.longitudinal.fitting import fit_handles
        from boardlab.model.longitudinal.frame import Frame

        frame = Frame(board, name, view, points)
        fraction = PchipInterpolator(frame.x, frame.q)
        # Across an internal Apex join the endpoint slopes alone can miss
        # the outline. Fit the proportional width at interior positions too.
        count = 12 if preview else 49
        t = (1 - np.cos(np.arange(1, count) * np.pi / count)) / 2
        x = (frame.x[:-1, None] + np.diff(frame.x)[:, None] * t).ravel()
        fit_handles(frame, points, x, frame.at(x)[1] * fraction(x), preview=preview)
    except (ArithmeticError, ValueError, ImportError) as exc:
        proportional_slopes(board, view, points)
        limit_to_half_board(points)
        return f"used proportional slopes only ({exc})"
