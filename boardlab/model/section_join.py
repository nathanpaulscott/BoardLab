"""Fit two facing handle lengths to a transverse profile in millimetres."""

from itertools import accumulate

from boardlab.model.bezier import blend, unit


def _sample(a, b, c, d):
    # Evaluate the cubic in power form for repeated trial lengths.
    h = 3 * (b - a)
    k = 3 * (c - 2 * b + a)
    j = d - a - h - k
    return [a + t * (h + t * (k + t * j)) for t in (i / 96 for i in range(97))]


def _distances(row):
    return list(accumulate((abs(b - a) for a, b in zip(row, row[1:])), initial=0.0))


def _spaced(row, distances):
    """Walk both shapes in traversal order, including vertical or folded rails."""
    j = 1
    for i in range(1, 65):
        target = distances[-1] * i / 65
        while distances[j] < target:
            j += 1
        length = distances[j] - distances[j - 1]
        t = (target - distances[j - 1]) / length if length else 0
        yield blend(row[j - 1], row[j], t)


def _dot(a, b):
    return sum((x.conjugate() * y).real for x, y in zip(a, b))


def section_handles(first, second):
    """Compare equal fractions of arc length, independent of knot parameterisation."""
    p, q, _, _ = first
    _, _, t, u = second
    d, e = unit(q - p), unit(t - u)
    old = _sample(*first) + _sample(*second)[1:]
    distances = _distances(old)
    extent = distances[-1]
    if not extent:
        return q - p, t - u
    targets = list(_spaced(old, distances))
    original = abs(q - p), abs(t - u)
    limits = [extent if length else 0.0 for length in original]
    # Keep collapsed arms collapsed. A monotone profile should not acquire a
    # fold by putting either control beyond the other end of the span.
    width = (u - p).real
    if width and all((b - a).real * width >= 0 for a, b in zip(old, old[1:])):
        for i, direction in enumerate((d, e)):
            if direction.real:
                limits[i] = min(limits[i], abs(width / direction.real))

    def residuals(x, y):
        row = _sample(p, p + d * x, u + e * y, u)
        return [a - b for a, b in zip(_spaced(row, _distances(row)), targets)]

    def error(x, y):
        delta = residuals(x, y)
        return _dot(delta, delta)

    def refine(x, y):
        # Damped two-variable least squares. Shortening one arm can require
        # lengthening the other, particularly at a near-vertical rail.
        step = extent * 1e-6
        damping = 1e-5
        loss = error(x, y)
        for _ in range(18):
            f = residuals(x, y)
            a = [(v - w) / step for v, w in zip(residuals(x + step, y), f)]
            b = [(v - w) / step for v, w in zip(residuals(x, y + step), f)]
            aa, bb, ab = _dot(a, a), _dot(b, b), _dot(a, b)
            af, bf = _dot(a, f), _dot(b, f)
            for _ in range(10):
                det = (aa + damping) * (bb + damping) - ab * ab
                dx = (ab * bf - (bb + damping) * af) / det
                dy = (ab * af - (aa + damping) * bf) / det
                i = min(limits[0], max(0, x + dx))
                j = min(limits[1], max(0, y + dy))
                if abs(i - x) + abs(j - y) < step:
                    return loss, x, y
                trial = error(i, j)
                if trial < loss:
                    loss, x, y = trial, i, j
                    damping = max(1e-8, damping / 4)
                    break
                damping *= 8
            else:
                break
        return loss, x, y

    # Keep the original arms as a baseline. A second interior start avoids
    # getting stuck with one short arm when approaching a tight bend.
    grid = [(limits[0] * i / 4, limits[1] * j / 4) for i in range(5) for j in range(5)]
    seed = min([original, *grid], key=lambda pair: error(*pair))
    _, x, y = min(refine(*seed), refine(limits[0] / 3, limits[1] / 3))
    return d * x, e * y
