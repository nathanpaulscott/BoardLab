"""Qt controls and shared display cache for calculated curves.

Only the editor owns this cache. It stays outside board history and S3DX.
"""

from time import perf_counter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QWidget

from boardlab.model.entities import SIDE, TOP
from boardlab.model.geometry import CalculatedCurves, curve_samples

# Attribute, view, display label, stroke colour and help text.
LINES = (
    (
        "outline",
        TOP,
        "Outline",
        "#ffcd55",
        "Actual widest point of each slice, at projected X.",
    ),
    (
        "developed_outline",
        TOP,
        "Developed Outline",
        "#ff86de",
        "Half-width plotted against bottom stringer distance from the tail. The design ruler stays unchanged.",
    ),
    (
        "true_apex",
        SIDE,
        "True Apex",
        "#70f6ff",
        "Height of the widest point, even if it differs from the Apex control point.",
    ),
    (
        "profile_top",
        SIDE,
        "Profile Top",
        "#d0ff87",
        "Highest point of each transverse section.",
    ),
    (
        "profile_bottom",
        SIDE,
        "Profile Bottom",
        "#ff9865",
        "Lowest point of each transverse section, including concaves.",
    ),
)


class CurveOverlays(QWidget):
    """Share one sampling pass between both canvases and all enabled lines."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.boxes = {}
        self.paths = None
        self.pending = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._batch)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        for i, (key, view, title, color, tip) in enumerate(LINES):
            box = QCheckBox(title)
            box.setStyleSheet(f"color:{color}")
            box.setToolTip(tip)
            self.boxes[key] = box
            if editor.settings is not None:
                box.setChecked(editor.settings.value("calculated/" + key, False, type=bool))
            box.toggled.connect(self._toggle)
            grid.addWidget(box, i + 1 if i < 2 else i - 1, 0 if view == TOP else 1)
        for col, title in enumerate(("TOP", "SIDE")):
            header = QLabel(title)
            header.setObjectName("heading")
            grid.addWidget(header, 0, col)
        self.status = QLabel()
        self.status.setStyleSheet("color:#93aec1;font-size:11px")
        grid.addWidget(self.status, 3, 0)

    def visible_keys(self, view):
        """List enabled paths in paint order for this view."""
        return [k for k, v, *_ in LINES if view == v and self.boxes[k].isChecked()]

    def _repaint(self):
        for view in (TOP, SIDE):
            self.editor.views[view].update()

    def _toggle(self):
        """Visibility changes reuse current geometry and do not dirty the document."""
        if self.editor.settings is not None:
            for key, box in self.boxes.items():
                self.editor.settings.setValue("calculated/" + key, box.isChecked())
        if not any(box.isChecked() for box in self.boxes.values()):
            self.invalidate()
        elif self.paths is None and not self.timer.isActive():
            self.invalidate()
        self._repaint()

    def invalidate(self, dragging=False):
        """Drop stale results. Wait until release before resampling a continuous drag."""
        self.timer.stop()
        self.paths = self.pending = None
        self.status.clear()
        if any(box.isChecked() for box in self.boxes.values()):
            self.status.setText("Editing…" if dragging else "Calculating…")
            if not dragging:
                self.timer.start(20)

    def _batch(self):
        """Yield to Qt after about 5 ms so editing can interrupt a pending pass."""
        if self.pending is None:
            self.pending = (curve_samples(self.editor.board), [])
        samples, rows = self.pending
        deadline = perf_counter() + 0.005
        while True:
            row = next(samples, None)
            if row is None:
                self.paths = CalculatedCurves.from_samples(rows)
                self.pending = None
                self.status.clear()
                self._repaint()
                return
            rows.append(row)
            if perf_counter() >= deadline:
                self.timer.start(1)
                return

    def draw(self, painter, canvas):
        """Draw dashed paths only. They never register hits or editable handles."""
        if self.paths is None:
            return
        painter.save()
        painter.setBrush(Qt.NoBrush)
        sx, sy = canvas.scales()
        origin = canvas.screen(0j)
        for key, view, _, color, _ in LINES:
            if view != canvas.view or not self.boxes[key].isChecked():
                continue
            pen = QPen(QColor(color), canvas.line_width(1.9), Qt.DashLine)
            painter.setPen(pen)
            points = getattr(self.paths, key)
            path = QPainterPath()
            signs = (1, -1) if view == TOP else (1,)
            for sign in signs:
                for i, (x, y) in enumerate(points):
                    fn = path.moveTo if i == 0 else path.lineTo
                    fn(origin.x() + sx * x, origin.y() - sign * sy * y)
            if view == TOP:
                for x, y in (points[0], points[-1]):
                    path.moveTo(origin.x() + sx * x, origin.y() - sy * y)
                    path.lineTo(origin.x() + sx * x, origin.y() + sy * y)
            painter.drawPath(path)
        painter.restore()
