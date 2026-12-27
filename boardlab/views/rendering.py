"""Paint layers in display order and collect screen hit locations."""

from math import floor

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtCore import QPointF as P
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen

from boardlab.model.bezier import cubic
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from boardlab.views.ghost_layer import draw_ghost
from boardlab.views.guide_layer import draw_guides
from boardlab.views.image_layer import draw_handles, draw_image
from boardlab.views.palette import (
    AXES,
    INK,
    LOCKED_GREY,
    MARKER_RADIUS,
    MINT,
    PARTS,
    RING_RADIUS,
    SELECTED_RADIUS,
)


def line_width(canvas, default):
    """Resolve the stroke in pixels from physical points or a relative percentage."""
    if canvas.e.prefs.line_absolute:
        return canvas.e.prefs.line_points * canvas.logicalDpiY() / 72
    return default * canvas.e.prefs.line_percent / 100


def paint(canvas):
    """Each layer shares a single painter, released even if a layer fails."""
    painter = QPainter(canvas)
    try:
        frame = Frame(canvas, painter)
        draw_image(canvas, painter)
        frame.grid()
        frame.references()
        if canvas.view == SECTION:
            frame.section()
        else:
            frame.longitudinal()
        frame.handles()
        frame.selection()
        frame.labels()
        draw_handles(canvas, painter)
        draw_guides(frame)
    finally:
        painter.end()


class Frame:
    """One repaint. Screen hits are collected only from the working geometry."""

    def __init__(self, canvas, painter):
        self.canvas = canvas
        self.painter = painter
        self.editor = canvas.e
        self.board = self.editor.board
        self.view = canvas.view
        self.scan = self.editor.preview
        self.before = self.editor.before if self.editor.prefs.show_saved_outline else None
        self.guide_color = QColor("#b8bec4")
        self.guide_color.setAlpha(110)
        self.nodes = []
        canvas.hits = []
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(canvas.rect(), QColor("#101e2b"))

    def pen(self, color, width=1, dashed=False):
        self.painter.setPen(QPen(QColor(color), width, Qt.DashLine if dashed else Qt.SolidLine))

    def line(self, a, c):
        self.painter.drawLine(QLineF(a, c))

    def trace(
        self,
        pts,
        color,
        width,
        mirror=False,
        offset=0,
        local=None,
        shift=0j,
        segments=False,
        scale=1.0,
    ):
        """Draw a chain of cubic spans with optional reflection and vertical alignment."""

        def project(z):
            if mirror:
                z = z.conjugate() if self.view == TOP else -z.conjugate()
            return self.canvas.screen(z * scale + shift + 1j * offset)

        if segments:
            # A plane cut can have disjoint parts near a tip or channel.
            path = QPainterPath()
            for a, b in pts:
                path.moveTo(project(a))
                path.lineTo(project(b))
        else:
            path = QPainterPath(project(pts[0].p))
            for a, c in zip(pts, pts[1:]):
                if a.segment("outgoing") is None and c.segment("incoming") is None:
                    path.lineTo(project(c.p))
                else:
                    path.cubicTo(*[project(p) for p in cubic(a, c)[1:]])
        self.pen(
            color,
            local * self.canvas.logicalDpiY() / 72 if local else self.canvas.line_width(width),
        )
        self.painter.drawPath(path)
        return path

    def locked_dot(self, pos):
        self.painter.setPen(Qt.NoPen)
        self.painter.setBrush(QColor(LOCKED_GREY))
        self.painter.drawEllipse(pos, MARKER_RADIUS, MARKER_RADIUS)
        self.painter.setBrush(Qt.NoBrush)

    def dot(self, key, part, z):
        pos = self.canvas.screen(z)
        active = self.editor.part is not None and key == self.editor.key
        self.canvas.hits.append((key, part, pos))
        if active and part == self.editor.part:
            return  # The selection is painted last, above overlapping points.
        locked = part == "anchor" and self.board.point_rules(*key).anchor_locked
        if locked:
            self.locked_dot(pos)
            return
        color = INK[PARTS.index(part)] if active else self.editor.color(key[1])
        self.pen(color, 1.05)
        self.painter.setBrush(QColor(color if active else "#101e2b"))
        self.painter.drawEllipse(pos, MARKER_RADIUS, MARKER_RADIUS)
        self.painter.setBrush(Qt.NoBrush)

    def grid(self):
        for axis, scale in enumerate(self.canvas.scales()):
            step = self.editor.prefs.units.grid(scale)
            lo = self.canvas.world(P(0, self.canvas.height()))
            hi = self.canvas.world(P(self.canvas.width(), 0))
            start, end = (lo.imag, hi.imag) if axis else (lo.real, hi.real)
            developed = not axis and self.view != SECTION and self.editor.prefs.along_stringer
            if developed:
                start, end = self.editor.display_x(start), self.editor.display_x(end)
                # Avoid excessive ruler density near a steeply rising nose.
                step = max(
                    step, self.editor.prefs.units.grid(scale * (hi.real - lo.real) / (end - start))
                )
            for j in range(floor(start / step) + 1, floor(end / step) + 1):
                val = j * step
                p = self.canvas.screen(
                    complex(self.editor.projected_x(val) if developed else val, val)
                )
                self.pen("#213444" if j else "#39576b")
                if axis:
                    self.line(P(0, p.y()), P(self.canvas.width(), p.y()))
                else:
                    self.line(P(p.x(), 0), P(p.x(), self.canvas.height()))
                self.pen("#718da2")
                if axis and 40 < p.y() < self.canvas.height() - 16:
                    self.painter.drawText(P(7, p.y() - 3), self.editor.prefs.units.show(val, True))
                if (
                    not axis
                    and 0
                    <= p.x()
                    < self.canvas.width()
                    - self.painter.fontMetrics().horizontalAdvance(
                        self.editor.prefs.units.show(val, True)
                    )
                    - 6
                ):
                    self.painter.drawText(
                        P(p.x() + 4, self.canvas.height() - 5),
                        self.editor.prefs.units.show(val, True),
                    )

    def references(self):
        paths = draw_ghost(self.editor, self.view, self.trace)
        if self.editor.scale_preview != 1:
            # A temporary comparison outline leaves the real design and hits intact.
            preview_colour = QColor("#ffcc70")
            for name in [APEX] if self.view == SECTION else self.board.names:
                if self.view == SECTION:
                    curve = self.board.slices[self.editor.station].curve
                elif (self.view, name) in self.editor.hidden or self.board.projection(
                    name, self.view
                ) is None:
                    continue
                else:
                    curve = self.board.curve(name, self.view)
                for mirror in (False, True) if self.view != SIDE else (False,):
                    self.trace(curve, preview_colour, 1.5, mirror, scale=self.editor.scale_preview)
        self.canvas.ghost_paths = []
        if paths:
            stroke = QPainterPathStroker()
            stroke.setWidth(8 + self.editor.ghost.width * self.canvas.logicalDpiY() / 72)
            self.canvas.ghost_paths = [stroke.createStroke(path) for path in paths]

    def section(self):
        live = self.scan if self.scan is not None else self.board.slices[self.editor.station]
        pts = live.curve
        if self.scan is None and self.editor.overlay.isChecked():
            ghost = QColor("#92cde6")
            ghost.setAlpha(113)
            for i, other in enumerate(self.board.slices):
                if i != self.editor.station:
                    for mirror in (False, True):
                        self.trace(other.curve, ghost, 1.6, mirror, self.canvas.offset(i))
        if self.before is not None and 0 <= live.x <= self.before.length:
            # Use the saved curves at the same physical X, including between
            # stations. Avoid copying a whole slice on each regular repaint.
            original = next((s for s in self.before.slices if s.x == live.x), None)
            if original is None:
                original = self.before.section_at(live.x)
            previous = original.curve
            if previous != pts:
                for mirror in (True, False):
                    self.trace(previous, self.guide_color, 1.35, mirror)
        if self.scan is not None:
            for mirror in (True, False):
                self.trace(pts, MINT, 2.1, mirror)
        else:
            self.trace(pts, "#7293a9", 1.7, True)
            self.trace(pts, "#dcf1fa", 2)
            self.nodes = [
                ((self.view, n, self.editor.station), a) for n, a in zip(self.board.names, pts)
            ]

    def reference_curves(self):
        """Draw changed and removed features behind the live curves, without hits."""
        if self.before is None:
            return
        current = {feature.id: feature for feature in self.board.longitudinal.values()}
        for saved in self.before.longitudinal.values():
            previous = saved.projections.get(self.view)
            live = current.get(saved.id)
            name = live.name if live else saved.name
            if previous is None or (self.view, name) in self.editor.hidden:
                continue
            if live and previous.curve == live.projections[self.view].curve:
                continue
            self.trace(previous.curve, self.guide_color, 1.35)
            if self.view == TOP:
                self.trace(previous.curve, self.guide_color, 1.35, True)

    def longitudinal(self):
        for i, s in enumerate(self.board.slices):
            x = self.canvas.screen(s.x).x()
            self.pen(
                "#e7bf77" if i == self.editor.station and self.scan is None else "#4a6476",
                1.2,
                True,
            )
            self.line(P(x, 26), P(x, self.canvas.height() - 18))
            self.painter.drawText(P(x - 4, 21), str(i + 1))
        self.reference_curves()
        for n in sorted(
            self.board.names, key=lambda n: self.view in self.board.longitudinal[n].editable
        ):
            if (self.view, n) in self.editor.hidden or (self.view == TOP and n in (DECK, BASE)):
                continue
            editable = self.view in self.board.longitudinal[n].editable
            pts = self.board.curve(n, self.view)
            color = QColor(self.editor.color(n))
            local = self.editor.styles.get(n, {}).get("width")
            if not editable:
                color.setAlpha(135)
            self.trace(pts, color, 2 if editable else 1.2, local=local)
            if self.view == TOP:
                self.trace(pts, color, 2 if editable else 1.2, mirror=True, local=local)
                if n == APEX:
                    for end in (pts[0].p, pts[-1].p):
                        self.line(self.canvas.screen(end), self.canvas.screen(end.conjugate()))
            if editable and self.scan is None:
                self.nodes.extend(((self.view, n, i), a) for i, a in enumerate(pts))
            elif self.scan is None:
                # Paint only. Locked markers must never enter the hit list.
                for point in pts:
                    self.locked_dot(self.canvas.screen(point.p))
                if self.editor.inactive_selection() and self.editor.key[:2] == (self.view, n):
                    _, index = self.editor.selected_geometry()
                    a = pts[index]
                    pos = a.at(self.editor.part) or a.p
                    if self.editor.part != "anchor":
                        self.pen("#9fb2c5", self.canvas.line_width(1.5), True)
                        self.line(self.canvas.screen(a.p), self.canvas.screen(pos))
                    self.pen("#9fb2c5", 1.5, True)
                    self.painter.drawEllipse(self.canvas.screen(pos), 6.0, 6.0)
        self.editor.calculated.draw(self.painter, self.canvas)
        if self.view == TOP and self.editor.prefs.show_fins and self.editor.board.fin_boxes:
            from boardlab.views.dialogs.fins import draw_boxes

            draw_boxes(
                self.painter,
                self.editor.board,
                self.editor.board.fin_boxes,
                self.canvas.screen,
                self.canvas.scales()[0],
                self.editor.prefs.fin_guides,
            )
        if self.scan is not None:
            x = self.canvas.screen(self.scan.x).x()
            self.pen("#ffd266", 1.8)
            self.line(P(x, 25), P(x, self.canvas.height() - 17))

    def handles(self):
        for key, a in self.nodes:
            if self.editor.part is not None and key == self.editor.key:
                for part, color in zip(PARTS[::2], INK[::2]):
                    p = a.at(part)
                    if p is not None:
                        self.pen(color, self.canvas.line_width(1.2))
                        self.line(self.canvas.screen(a.p), self.canvas.screen(p))
                        self.dot(key, part, p)
        for key, a in self.nodes:
            self.dot(key, "anchor", a.p)

    def selection(self):
        for key, part, pos in self.canvas.hits:
            if key == self.editor.key and part == self.editor.part:
                locked = part == "anchor" and self.board.point_rules(*key).anchor_locked
                # Repaint the chosen part last. Even a zero-length handle
                # must remain visible above the anchor at the same pixel.
                color = LOCKED_GREY if locked else INK[PARTS.index(part)]
                if locked:
                    self.locked_dot(pos)
                else:
                    self.pen(color, 0.65)
                    self.painter.setBrush(QColor(color))
                    self.painter.drawEllipse(pos, SELECTED_RADIUS, SELECTED_RADIUS)
                    self.painter.setBrush(Qt.NoBrush)
                crowded = any(
                    (k, t) != (key, part) and QLineF(pos, p).length() < 8
                    for k, t, p in self.canvas.hits
                )
                if crowded:
                    text = part.title()
                    width = self.painter.fontMetrics().horizontalAdvance(text) + 14
                    x = max(4, min(self.canvas.width() - width - 4, pos.x() + 12))
                    y = max(26, min(self.canvas.height() - 42, pos.y() - 31))
                    self.painter.fillRect(QRectF(x, y, width, 20), QColor("#0a1724"))
                    self.pen(color)
                    self.painter.drawText(P(x + 7, y + 15), text)
                ring = 6.0 if locked else RING_RADIUS
                self.pen("#0b1824", 4 if locked else 2)
                self.painter.drawEllipse(pos, ring, ring)
                self.pen("#9fb2c5" if locked else "#ffd266", 2 if locked else 1, locked)
                self.painter.drawEllipse(pos, ring, ring)

    def labels(self):
        self.painter.fillRect(
            0,
            0,
            self.canvas.width(),
            2,
            QColor(MINT if self.editor.key[0] == self.view else "#253e50"),
        )
        self.pen("#c6dbe7")
        label = f"{self.view.upper()}   /   {AXES[self.view]}"
        if self.view == SECTION and self.scan is not None:
            self.pen(MINT)
            label += f"     SCAN    ·    X {self.editor.prefs.units.show(self.editor.display_x(self.scan.x), True)} {self.editor.prefs.units.symbol}"
        elif self.view == SECTION:
            label += f"     {self.board.slice_label(self.editor.station)}   ·   X {self.editor.prefs.units.show(self.editor.display_x(self.board.slices[self.editor.station].x), True)} {self.editor.prefs.units.symbol}"
            if self.canvas.width() > 650:
                label += "     /     " + ("Absolute" if self.editor.absolute.isChecked() else "Fit")
                if self.editor.overlay.isChecked():
                    label += "    ·    " + (
                        "Bottom aligned" if self.editor.prefs.align else "Actual Z"
                    )
        self.painter.drawText(P(54 if self.view != SECTION else 14, 21), label)
        sx, sy = self.canvas.scales()
        self.pen("#96b1c4")
        self.painter.drawText(
            P(self.canvas.width() - 164, 21), f"{self.canvas.zoom:.2f}×    V/H {sy / sx:.2f}"
        )
