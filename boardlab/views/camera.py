"""Physical coordinates, viewport framing and zoom."""

from PySide6.QtCore import QPointF as P

from boardlab.model.entities import BASE, SECTION, SIDE, TOP
from boardlab.model.measurements import stringer
from boardlab.views.palette import PARTS


def offset(canvas, index):
    """Return a visual Z shift in mm for bottom-aligned slice comparisons."""
    e = canvas.e
    if e.preview is not None and e.prefs.follow_bottom:
        return e.preview.points[BASE].p.imag - e.board.slices[index].points[BASE].p.imag
    if e.preview is not None or not (e.overlay.isChecked() and e.prefs.align):
        return 0
    slices = e.board.slices
    return slices[e.station].points[BASE].p.imag - slices[index].points[BASE].p.imag


def fit(canvas):
    """Recompute the camera framing from the geometry in this projection."""
    e = canvas.e
    b = e.board
    if canvas.view == SECTION:
        indices = (
            range(len(b.slices))
            if e.preview is not None or e.absolute.isChecked() or e.overlay.isChecked()
            else [e.station]
        )
        coords = [
            a.at(part) + 1j * canvas.offset(i)
            for i in indices
            for a in b.slices[i].points.values()
            for part in PARTS
            if a.at(part) is not None
        ]
        low = min(z.imag for z in coords)
        high = max(z.imag for z in coords)
        canvas.center = complex(0, (low + high) / 2)
        canvas.span = (
            max(20, 2.24 * max(abs(z.real) for z in coords)),
            max(20, (high - low) * 1.35),
        )
    else:
        coords = [
            a.at(part)
            for n in b.names
            if b.projection(n, canvas.view) is not None
            for a in b.curve(n, canvas.view)
            for part in PARTS
            if a.at(part) is not None
        ]
        enabled = e.calculated.visible_keys(canvas.view)
        if e.calculated.paths:
            for key in enabled:
                coords.extend(map(complex, getattr(e.calculated.paths, key)))
        low = min(z.imag for z in coords)
        high = max(z.imag for z in coords)
        if canvas.view == TOP:
            length = stringer(b).length if "developed_outline" in enabled else b.length
            canvas.center = complex(length / 2, 0)
            canvas.span = length * 1.08, max(20, max(abs(low), abs(high)) * 2.23)
        else:
            canvas.center = complex(b.length / 2, (low + high) / 2)
            canvas.span = b.length * 1.08, max(20, (high - low) * 1.12)
    canvas.zoom = 1
    canvas.update()


def scales(canvas):
    """Return pixels per mm on each axis, including Side vertical exaggeration."""
    x = canvas.width() / canvas.span[0]
    y = (canvas.height() - 46) / canvas.span[1]
    if canvas.view in (TOP, SECTION):
        x = y = min(x, y)
    if canvas.view == SIDE:
        x = min(x, y / canvas.e.prefs.z_factor)
        y = x * canvas.e.prefs.z_factor
    return x * canvas.zoom, y * canvas.zoom


def screen(canvas, p):
    """Map a complex model position to Qt pixels, reversing the vertical axis."""
    x, y = canvas.scales()
    d = p - canvas.center
    return P(canvas.width() / 2 + d.real * x, canvas.height() / 2 + 5 - d.imag * y)


def world(canvas, p):
    """Invert screen for picking and dragging, including unequal Side scales."""
    x, y = canvas.scales()
    return canvas.center + complex(
        (p.x() - canvas.width() / 2) / x, (canvas.height() / 2 + 5 - p.y()) / y
    )


def wheelEvent(canvas, event):
    """Zoom about the cursor by keeping its model position fixed."""
    pos = event.position()
    old = canvas.world(pos)
    canvas.zoom = max(0.2, min(150, canvas.zoom * 1.2 ** (event.angleDelta().y() / 120)))
    canvas.center += old - canvas.world(pos)
    canvas.update()
