"""Plan constraints shared by numerical fits and dependency-free previews."""


def limit_to_half_board(points):
    """Keep automatic Top controls inside the nonnegative half-plane.

    The cubic lies in the convex hull of its controls. Shortening an offending
    arm along its ray preserves the join direction and the opposite arm. A
    smooth interior knot on the stringer itself needs a horizontal tangent.
    """
    for point in points:
        width = point.p.imag
        if width < 0 or point.mode == "Angular":
            continue
        if width == 0 and point.incoming is not None and point.outgoing is not None:
            point.incoming = complex(point.incoming.real)
            point.outgoing = complex(point.outgoing.real)
            continue
        for part in ("incoming", "outgoing"):
            arm = getattr(point, part)
            if arm is not None and arm.imag < -width:
                scale = width / -arm.imag
                setattr(point, part, complex(scale * arm.real, -width))
