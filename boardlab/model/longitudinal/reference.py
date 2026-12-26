"""Shared reference slopes and arm lengths used to initialise the fits."""

from boardlab.model.bezier import reference_span, slope_blend, value
from boardlab.model.entities import APEX, BASE, DECK, SIDE, TOP


def calculate_tangents(board, pts, view):
    """Initialise reference handles on the supplied longitudinal knots.

    In Top, scale the Apex handle height by the local fraction of half-width. In
    Side, interpolate the two stringer slopes by height within the local thickness.
    Reference spans use the target projection's own knot spacing.
    """
    primary = board.curve(APEX if view == TOP else DECK, view)
    bottom = board.curve(BASE, SIDE)
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        xs = a.p.real, b.p.real
        upper = reference_span(primary, *xs)
        lower = reference_span(bottom, *xs) if view == SIDE else None
        for k, (pt, part) in enumerate(((a, "outgoing"), (b, "incoming"))):
            if view == TOP:
                width = value(primary, pt.p.real)
                fraction = pt.p.imag / width if width > 1e-9 else 0
                vector = complex(upper[k].real, upper[k].imag * max(0, min(1, fraction)))
            else:
                base = value(bottom, pt.p.real)
                thickness = value(primary, pt.p.real) - base
                fraction = (pt.p.imag - base) / thickness if abs(thickness) > 1e-9 else 0.5
                vector = slope_blend(lower[k], upper[k], max(0, min(1, fraction)))
            setattr(pt, part, vector)
    for pt in pts:
        pt.mode, pt.direction = "Continuous", 1
        if (
            pt.incoming
            and pt.outgoing
            and abs((pt.incoming.conjugate() * pt.outgoing).imag) > 1e-7
        ):
            pt.mode = "Angular"
