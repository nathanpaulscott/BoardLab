"""Translate keyboard and pointer gestures into editor commands."""

from PySide6.QtCore import QLineF, Qt
from PySide6.QtWidgets import QWidget

from boardlab.model.entities import SECTION, TOP
from boardlab.views import guide_layer, image_layer
from boardlab.views.palette import AXES


def keyPressEvent(canvas, event):
    """Handle slice copy/paste and constrained nudges in the focused view.

    Steps are in mm regardless of the displayed unit. Longitudinal nudges along the
    stringer use the same ruler conversion as numeric entry.
    """
    if canvas.e.preview is not None:
        return QWidget.keyPressEvent(canvas, event)
    if guide_layer.key_press(canvas, event):
        return
    if (
        canvas.view == SECTION
        and not canvas.drag
        and not canvas.pending
        and event.modifiers() == Qt.ControlModifier
    ):
        if event.key() == Qt.Key_C:
            return canvas.e.copy_profile()
        if event.key() == Qt.Key_V:
            return canvas.e.paste_profile()
    directions = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: 1j, Qt.Key_Down: -1j}
    direction = directions.get(event.key())
    e = canvas.e
    mods = event.modifiers()
    step = 0.01 if mods & Qt.ControlModifier else 1.0 if mods & Qt.ShiftModifier else 0.1
    if e.app.images.active == canvas.view:
        if direction is not None and canvas.pan is None:
            e.app.images.nudge(10 * step * direction)
            event.accept()
        return
    if direction is not None and e.ghost.selected == canvas.view and e.part is None:
        if not e.ghost.drag and canvas.pan is None and not canvas.pending:
            e.ghost.move(canvas.view, 10 * step * direction)
        event.accept()
        return
    if (
        direction is None
        or e.part is None
        or e.inactive_selection()
        or canvas.drag
        or canvas.pending
        or canvas.pan is not None
        or canvas.view != e.key[0]
        or (canvas.view != SECTION and (canvas.view, e.key[1]) in e.hidden)
    ):
        return QWidget.keyPressEvent(canvas, event)
    e.run_edit(e.editing.nudge, direction, step)
    event.accept()


def mousePressEvent(canvas, event):
    """Route a press to selection, dragging, panning or context actions."""
    canvas.setFocus(Qt.MouseFocusReason)
    ghost = canvas.e.ghost
    if ghost.selected:
        ghost.cancel()
    pos = event.position()
    if canvas.e.preview is not None:
        canvas.e.stop_scan()
        return
    if (
        canvas.view == TOP
        and event.button() == Qt.LeftButton
        and event.modifiers() & Qt.ShiftModifier
    ):
        canvas.setCursor(Qt.CrossCursor)
        canvas.e.scan(canvas.world(pos).real)
        return
    if image_layer.press(canvas, event):
        return
    if guide_layer.press(canvas, event):
        return
    hits = canvas.nearby(pos)
    canvas.pending = None
    if event.button() == Qt.MiddleButton:
        canvas.pan = canvas.world(pos)
    elif event.button() == Qt.RightButton or len(hits) > 1:
        canvas.pending = (pos, hits, event.button())
    elif hits:
        key, part, p = hits[0]
        canvas.e.select(key, part)
        if event.button() == Qt.LeftButton:
            canvas.e.history.begin_drag()
            canvas.drag = (part, p - pos)
        else:
            canvas.e.focus_field(part)
    elif event.button() == Qt.LeftButton:
        canvas.e.deselect()
        if canvas.ghost_hit(pos):
            ghost.begin_drag(canvas.view, canvas.world(pos))
            canvas.setCursor(Qt.ClosedHandCursor)
            return
        for i, s in enumerate(canvas.e.board.slices if canvas.view != SECTION else []):
            if abs(canvas.screen(s.x).x() - pos.x()) < 8:
                canvas.e.set_station(i)
                canvas.e.deselect()
                return
        canvas.pan = canvas.world(pos)
    else:
        canvas.pan = canvas.world(pos)


def mouseMoveEvent(canvas, event):
    """Update a scan, pending pick, pan, drag or coordinate readout.

    Use the original grab offset to avoid snapping the point to the cursor. The
    editing controller retains the original geometry until release or cancellation.
    """
    pos = event.position()
    z = canvas.world(pos)
    if canvas.e.preview is not None:
        if canvas.view == TOP:
            canvas.e.scan(z.real)
        return
    if guide_layer.move(canvas, event):
        return
    images = canvas.e.app.images
    if images.active == canvas.view and canvas.pan is None:
        if images.drag:
            images.move(z)
        else:
            image_layer.hover(canvas, pos)
        return
    ghost = canvas.e.ghost
    if ghost.drag and ghost.selected == canvas.view:
        ghost.drag_to(z)
        return
    if canvas.pending:
        start, hits, button = canvas.pending
        threshold = 1 if canvas.e.part in ("incoming", "outgoing") else 3
        if button != Qt.LeftButton or QLineF(start, pos).length() < threshold:
            return
        # Only the previously selected part can be dragged through a cluster.
        current = next((h for h in hits if h[:2] == (canvas.e.key, canvas.e.part)), None)
        if current is None:
            return
        canvas.pending = None
        _, part, p = current
        canvas.e.history.begin_drag()
        canvas.drag = (part, p - start)
    if canvas.pan is not None:
        canvas.center += canvas.pan - z
        canvas.update()
    elif canvas.drag:
        part, offset = canvas.drag
        target = canvas.world(pos + offset)
        if abs(target) < 1e6:
            try:
                sx, sy = canvas.scales()
                canvas.e.editing.update_drag(part, target, vertical_scale=sy / sx)
            except ValueError:
                canvas.drag = None
    else:
        canvas.setCursor(
            Qt.OpenHandCursor if canvas.hit(pos) or canvas.ghost_hit(pos) else Qt.CrossCursor
        )
    a, b = AXES[canvas.view]
    canvas.e.pointer.setText(
        f"{canvas.view}     {a}  {canvas.e.prefs.units.show(canvas.e.display_x(z.real, canvas.view), True)}     {b}  {canvas.e.prefs.units.show(z.imag, True)}   {canvas.e.prefs.units.symbol}"
    )


def mouseReleaseEvent(canvas, event):
    """Resolve a pending click or commit a complete drag as one history entry."""
    if guide_layer.move(canvas, event, True):
        return
    images = canvas.e.app.images
    if images.active == canvas.view and images.drag:
        images.move(canvas.world(event.position()), release=True)
        image_layer.hover(canvas, event.position())
        return
    ghost = canvas.e.ghost
    if ghost.drag and ghost.selected == canvas.view:
        ghost.drag_to(canvas.world(event.position()), release=True)
        canvas.setCursor(Qt.OpenHandCursor)
        return
    if canvas.pending:
        start, hits, button = canvas.pending
        canvas.pending = None
        if button == event.button():
            canvas.choose_point(start, hits, button == Qt.RightButton)
        return
    if canvas.drag:
        canvas.e.history.end_drag()
    canvas.drag = canvas.pan = None


def mouseDoubleClickEvent(canvas, event):
    """Fit this view on a double-click away from selectable geometry."""
    if canvas.e.app.images.active != canvas.view and not canvas.hit(event.position()):
        canvas.fit()
