"""Recover a split cubic or approximate a join after knot deletion."""

from boardlab.model.bezier import Point, blend, cubic, subdivide, unit, value


def joined_handles(left, mid, right, plan=False, section=False, source=None):
    """Fit only the two handles facing the removed knot.

    Longitudinal error is measured at fixed physical X. For transverse
    families (which can fold back in Y), use the estimated split parameter.
    """
    p, q, r, m = cubic(left, mid)
    _, s, t, u = cubic(mid, right)
    a, b = abs(m - r), abs(s - m)
    fraction = a / (a + b) if a + b > 1e-12 else 0.5
    width = (u - p).real
    if not section and width <= 0:
        raise ValueError("Invalid guide span")

    # Invert de Casteljau when the join was a shape-preserving insertion.
    if source is None and 1e-9 < fraction < 1 - 1e-9:
        v = (q - p) / fraction
        w = (t - u) / (1 - fraction)
        left_point, h = Point(p, None, v), Point(u, w)
        knot = subdivide(left_point, h, fraction)
        if (section or 0 <= v.real <= width and -width <= w.real <= 0) and max(
            abs(knot.p - m),
            abs(knot.p + knot.incoming - r),
            abs(knot.p + knot.outgoing - s),
        ) < 1e-8:
            return v, w
    if section:
        # Preserve the surviving tangent directions. Fit both lengths together.
        d, e = unit(q - p), unit(t - u)
        aa = bb = ab = ay = by = 0.0
        for i in range(1, 65):
            f = i / 65
            if f < fraction:
                controls = (p, q, r, m)
                z = f / fraction
            else:
                controls = (m, s, t, u)
                z = (f - fraction) / (1 - fraction)
            P, Q, R, S = controls
            desired = (
                (1 - z) ** 3 * P + 3 * z * (1 - z) ** 2 * Q + 3 * z * z * (1 - z) * R + z**3 * S
            )
            delta = desired - blend(p, u, f * f * (3 - 2 * f))
            A = 3 * f * (1 - f) ** 2 * d
            B = 3 * f * f * (1 - f) * e
            aa += abs(A) ** 2
            bb += abs(B) ** 2
            ab += (A.conjugate() * B).real
            ay += (A.conjugate() * delta).real
            by += (B.conjugate() * delta).real
        det = aa * bb - ab * ab
        lengths = [
            (abs(q - p), abs(t - u)),
            ((ay * bb - by * ab) / det, (by * aa - ay * ab) / det),
            (0, by / bb),
            (ay / aa, 0),
        ]

        def error(pair):
            """Score a candidate pair of transverse handle lengths."""
            x, y = pair
            return aa * x * x + bb * y * y + 2 * (ab * x * y - ay * x - by * y)

        x, y = min(
            (
                pair
                for pair in lengths
                if min(pair) >= 0 and (pair[0] == 0 or q != p) and (pair[1] == 0 or t != u)
            ),
            key=error,
        )
        return d * x, e * y

    # A continuous interior join retains its tangent line. Free endpoints
    # and angular points can rotate. Vertical handles have a free ordinate.
    def constraint(node, vector, outer):
        """Determine which components of a surviving handle may change."""
        if source is not None:
            if not vector:
                return "zero"
            return "line" if abs(vector.real) > 1e-10 else "vertical"
        if node.mode == "Horizontal":
            return "horizontal"
        if node.mode == "Vertical":
            return "vertical"
        if node.mode == "Angular" or (node.mode == "Continuous" and outer is None):
            return "free"
        if not vector:
            return "zero"
        return "line" if abs(vector.real) > 1e-10 else "vertical"

    lkind = constraint(left, q - p, left.incoming)
    rkind = constraint(right, t - u, right.outgoing)
    xmax = 0.0 if lkind in ("zero", "vertical") else 1.0
    ymax = 0.0 if rkind in ("zero", "vertical") else 1.0
    # Uniform samples plus the original join. Fit Y ordinates by linear
    # least squares for each candidate pair of normalised handle X lengths.
    original = source if source is not None else [left, mid, right]
    samples = [(j / 64, value(original, p.real + width * j / 64)) for j in range(1, 64)]
    samples.append(((m.real - p.real) / width, m.imag))

    def ordinate(kind, old, dx):
        """Express a candidate control height in terms of its constraints."""
        if kind in ("free", "vertical"):
            return None
        if kind == "line":
            return old.imag * dx / old.real
        return 0.0

    def fit(x, y):
        """Fit ordinates and score one pair of longitudinal control positions."""
        dx, dy = x * width, -y * width
        left_delta = ordinate(lkind, q - p, dx)
        h = ordinate(rkind, t - u, dy)
        aa = bb = ab = ay = by = ss = 0.0
        for target, height in samples:
            low, high = 0.0, 1.0
            for _ in range(27):
                f = (low + high) * 0.5
                if f * (3 * x * (1 - f) ** 2 + f * (3 * (1 - y) * (1 - f) + f)) < target:
                    low = f
                else:
                    high = f
            A = 3 * f * (1 - f) ** 2
            B = 3 * f * f * (1 - f)
            residual = height - blend(p.imag, u.imag, f * f * (3 - 2 * f))
            aa += A * A
            bb += B * B
            ab += A * B
            ay += A * residual
            by += B * residual
            ss += residual * residual
        if left_delta is None and h is None:
            det = aa * bb - ab * ab
            left_delta, h = (ay * bb - by * ab) / det, (by * aa - ay * ab) / det
        elif left_delta is None:
            left_delta = (ay - h * ab) / aa
        elif h is None:
            h = (by - left_delta * ab) / bb
        if plan and lkind in ("free", "vertical"):
            left_delta = max(-p.imag, left_delta)
        if plan and rkind in ("free", "vertical"):
            h = max(-u.imag, h)
        # A vertical control at a smooth join must stay on its original ray.
        if lkind == "vertical" and left_delta * (q - p).imag < 0:
            left_delta = 0.0
        if rkind == "vertical" and h * (t - u).imag < 0:
            h = 0.0
        error = (
            ss
            + aa * left_delta * left_delta
            + bb * h * h
            + 2 * (ab * left_delta * h - ay * left_delta - by * h)
        )
        return error, complex(dx, left_delta), complex(dy, h)

    # Include unchanged handles as a baseline, then refine a coarse bounded search.
    best = (
        sum((value([left, right], p.real + width * x) - z) ** 2 for x, z in samples),
        q - p,
        t - u,
    )
    # For an automatic join preserve the direction, including at the board
    # ends. Bound the scale to avoid making a tangent vanish or fold back.
    if best[0] < 1e-16:
        return best[1], best[2]
    cache = {}

    def consider(x, y):
        """Keep a candidate only if it improves the current fit."""
        nonlocal best
        xy = (min(xmax, max(0.0, x)), min(ymax, max(0.0, y)))
        if xy not in cache:
            cache[xy] = fit(*xy)
        if source is not None:
            for previous, candidate in zip((q - p, t - u), cache[xy][1:]):
                if previous and not 0.02 <= abs(candidate / previous) <= 8:
                    return
        if cache[xy][0] < best[0]:
            best = cache[xy]

    consider((q - p).real / width, (u - t).real / width)
    for i in range(6):
        for j in range(6):
            consider(i / 5, j / 5)
    step = 0.1
    for _ in range(16):
        x, y = best[1].real / width, -best[2].real / width
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                consider(x + i * step, y + j * step)
        step *= 0.5
    return best[1], best[2]
