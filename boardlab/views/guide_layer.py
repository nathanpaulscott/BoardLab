"""Constant-size measurement marks, preview outlines and guide-specific input."""

from PySide6.QtCore import QLineF, QPointF, Qt
from PySide6.QtGui import QColor, QPen

from boardlab.model.entities import SECTION, SIDE
from boardlab.model.geometry import section_extents
from boardlab.model.guides import LOWER, UPPER, longitudinal_end, plane

GREEN = "#74e59a"
BLUE = "#448cff"
ANCHOR_COLORS = {"Tail": GREEN, "Nose": BLUE, UPPER: GREEN, LOWER: BLUE}
SHARED_COLOR = "#ff4242"


def guide_color(key):
    """Use the same surface colours in the canvas and the measurement selector."""
    return "#ff8426" if key == LOWER else "#ffe434"


def anchor_color(guides, key, point, shared):
    """Use the same anchor colours on the canvas and in the measurement table."""
    if key in (UPPER, LOWER):
        if point == shared:
            return SHARED_COLOR
        if not guides.locked(key, point):
            return None
        return ANCHOR_COLORS[key]
    return ANCHOR_COLORS.get(longitudinal_end(point.real, guides.document.board.length))


def draw_guides(frame):
    editor = frame.editor
    model = editor.app.guides
    fitting = editor.app.fitting
    view = frame.view
    if frame.scan is not None and view == SECTION:
        return
    if fitting.preview is not None and fitting.options.view == view:
        chain = fitting.options.chain(fitting.preview)
        for mirror in (False, True) if view != SIDE else (False,):
            frame.trace(chain, "#ff79de", 2, mirror)
    if view in model.hidden:
        return
    painter = frame.painter
    painter.save()
    painter.setBrush(Qt.NoBrush)
    area = frame.canvas.rect().adjusted(-8, -8, 8, 8)
    shared = model.shared() if view == SECTION else None
    drawn = False
    for key, points in model.visible_sets().items():
        if plane(key) != view:
            continue
        for i, point in enumerate(points):
            if point == shared:
                if drawn:
                    continue
                drawn = True
            p = frame.canvas.screen(point)
            if not area.contains(p.toPoint()):
                continue
            anchor = anchor_color(model, key, point, shared)
            stroke = 2.3 if anchor else 1.9
            for color, width in (("#172130", stroke + 1.9), (anchor or guide_color(key), stroke)):
                painter.setPen(QPen(QColor(color), width))
                for diagonal in (QPointF(4, 4), QPointF(4, -4)):
                    painter.drawLine(QLineF(p - diagonal, p + diagonal))
            selected = model.selected
            if selected == (key, i) or (
                point == shared
                and selected
                and selected[0] in (UPPER, LOWER)
                and shared in model.points(selected[0])[selected[1] : selected[1] + 1]
            ):
                painter.drawEllipse(p, 8, 8)
    painter.restore()


def reading(canvas, pos):
    """Resolve the nearest pixel on a boundary to its exact physical coordinate."""
    p = canvas.world(pos)
    end = (
        canvas.e.board.length
        if canvas.view != SECTION
        else section_extents(canvas.e.board.slices[canvas.e.station]).half_width
    )
    for x in (0, end):
        if abs(canvas.screen(complex(x, 0)).x() - pos.x()) <= 0.5:
            return complex(x, p.imag)
    return p


def hidden_view(model, view):
    """Return the canvas to ordinary board editing when all guides are hidden."""
    return {UPPER, LOWER} <= model.hidden if view == SECTION else view in model.hidden


def press(canvas, event):
    e = canvas.e
    model = e.app.guides
    dialog = e.guide_tools.dialog
    if (
        not dialog
        or not dialog.isVisible()
        or hidden_view(model, canvas.view)
        or not dialog.edit.isChecked()
        or event.button() != Qt.LeftButton
    ):
        return False
    active = dialog.surface.currentText() if canvas.view == SECTION else canvas.view
    point = reading(canvas, event.position())
    endpoint = model.endpoint(active, point.real)
    candidates = [
        (QLineF(event.position(), canvas.screen(p)).length(), key != active, key, i)
        for key, pts in model.visible_sets().items()
        if plane(key) == canvas.view
        and (endpoint is None or key == active or active in model.hidden)
        for i, p in enumerate(pts)
        if endpoint is None or abs(p.real - endpoint.real) < 1e-8
    ]
    if not candidates or min(candidates)[0] > 9:
        if active in model.hidden:
            return True
        dialog.choose_key(active)
        if max(abs(point.real), abs(point.imag)) <= 1e6:
            model.place(active, point, canvas=True)
        return True
    _, _, key, index = min(candidates)
    dialog.choose_key(key)
    canvas.guide_press = event.position()
    canvas.guide_offset = canvas.screen(model.points(key)[index]) - event.position()
    model.begin(key, index)
    if model.drag:
        canvas.setCursor(Qt.ClosedHandCursor)
    return True


def move(canvas, event, release=False):
    model = canvas.e.app.guides
    if not model.drag or plane(model.drag[0]) != canvas.view:
        return False
    # A click alone must preserve the original measurement, even when a
    # rounded pixel lies on a boundary or the imported point is out of range.
    if event.position() == canvas.guide_press:
        if release:
            model.finish(True)
            canvas.unsetCursor()
        return True
    model.move(reading(canvas, event.position() + canvas.guide_offset))
    if release:
        model.finish()
        canvas.unsetCursor()
    return True


def key_press(canvas, event):
    e = canvas.e
    model = e.app.guides
    dialog = e.guide_tools.dialog
    if (
        not dialog
        or not dialog.isVisible()
        or not dialog.edit.isChecked()
        or hidden_view(model, canvas.view)
    ):
        return False
    if (
        not model.selected
        or model.selected[0] in model.hidden
        or plane(model.selected[0]) != canvas.view
        or model.drag
    ):
        return event.key() in (Qt.Key_Delete, Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down)
    key, index = model.selected
    if event.key() == Qt.Key_Delete:
        points = model.points(key)
        model.replace(key, points[:index] + points[index + 1 :])
        return True
    direction = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: 1j, Qt.Key_Down: -1j}.get(event.key())
    if direction is None:
        return False
    mods = event.modifiers()
    step = 0.01 if mods & Qt.ControlModifier else 1 if mods & Qt.ShiftModifier else 0.1
    model.move(model.points(key)[index] + step * direction)
    return True
