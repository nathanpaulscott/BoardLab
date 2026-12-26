"""Qt adapter for original pixels, projected image bounds and screen picking."""

from math import atan2, pi
from pathlib import Path

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QColor, QImageReader, QPainter, QPen, QPolygonF, QTransform

CORNERS = (-1 + 1j, 1 + 1j, 1 - 1j, -1 - 1j)
EDGES = (1j, 1 + 0j, -1j, -1 + 0j)


def decode(path: Path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString())
    image.setDevicePixelRatio(1)
    return image


def draw_image(canvas, painter):
    tools = canvas.e.image_tools
    view = canvas.view
    if not tools.model.displayed(view):
        return
    layer = tools.model.layers[view]
    image = tools.pixels[view]
    # Map source pixels directly into the camera. Rotation precedes Side Z exaggeration.
    origin, right, _, bottom = (canvas.screen(layer.pose.point(h)) for h in CORNERS)
    u = (right - origin) / image.width()
    v = (bottom - origin) / image.height()
    painter.save()
    try:
        painter.setOpacity(layer.opacity)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setTransform(QTransform(u.x(), u.y(), v.x(), v.y(), origin.x(), origin.y()))
        painter.drawImage(0, 0, image)
    finally:
        painter.restore()


def draw_handles(canvas, painter):
    model = canvas.e.app.images
    if model.active != canvas.view:
        return
    pose = model.layers[canvas.view].pose
    painter.save()
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor("#ffdd85"), 1, Qt.DashLine))
    painter.drawPolygon(QPolygonF([canvas.screen(pose.point(h)) for h in CORNERS]))
    painter.setPen(QPen(QColor("#142534"), 1))
    painter.setBrush(QColor("#ffdd85"))
    for h in CORNERS + EDGES:
        p = canvas.screen(pose.point(h))
        painter.drawRect(QRectF(p.x() - 4, p.y() - 4, 8, 8))
    painter.restore()


def pick(canvas, pos):
    """Return the closest handle, an entire edge, the interior (0j), or None."""
    pose = canvas.e.app.images.layers[canvas.view].pose
    points = [canvas.screen(pose.point(h)) for h in CORNERS]
    distance, idx = min((QLineF(pos, p).length(), i) for i, p in enumerate(points))
    if distance <= 8:
        return CORNERS[idx]
    nearest = (6.0, None)
    for i, a in enumerate(points):
        v = points[(i + 1) % 4] - a
        d = pos - a
        t = max(0, min(1, (d.x() * v.x() + d.y() * v.y()) / max(1e-15, v.x() ** 2 + v.y() ** 2)))
        distance = QLineF(a + t * v, pos).length()
        if distance < nearest[0]:
            nearest = distance, EDGES[i]
    if nearest[1] is not None:
        return nearest[1]
    local = (canvas.world(pos) - pose.center) / pose.axis
    if abs(local.real) <= pose.width / 2 and abs(local.imag) <= pose.height / 2:
        return 0j
    return None


def hover(canvas, pos):
    h = pick(canvas, pos)
    if h is None:
        canvas.setCursor(Qt.OpenHandCursor)
    elif not h:
        canvas.setCursor(Qt.SizeAllCursor)
    else:
        pose = canvas.e.app.images.layers[canvas.view].pose
        direction = pose.axis * h
        sx, sy = canvas.scales()
        index = round(atan2(direction.imag * sy, direction.real * sx) * 4 / pi) % 4
        canvas.setCursor(
            (Qt.SizeHorCursor, Qt.SizeBDiagCursor, Qt.SizeVerCursor, Qt.SizeFDiagCursor)[index]
        )


def press(canvas, event):
    """Consume edits only in the selected pane. Empty space and middle drag pan."""
    model = canvas.e.app.images
    if model.active != canvas.view:
        return False
    if event.button() == Qt.RightButton:
        model.escape()
    else:
        h = pick(canvas, event.position()) if event.button() == Qt.LeftButton else None
        point = canvas.world(event.position())
        if h is None:
            canvas.pan = point
        else:
            model.begin(h, point)
        canvas.setCursor(Qt.ClosedHandCursor)
    return True
