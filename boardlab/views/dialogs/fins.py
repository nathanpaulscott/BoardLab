"""Top-only fin rendering and a transactional placement editor."""

from dataclasses import replace
from math import atan, degrees, radians, tan

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from boardlab.model.entities import TOP
from boardlab.model.fins import half_width, starter


def draw_boxes(q, board, groups, screen, scale, guides, selected=None):
    """Paint both hands from one definition. Guides start at the fin reference."""
    q.save()
    q.setRenderHint(QPainter.Antialiasing)
    for f in groups:
        y = f.lateral(board)
        c = f.centre(board)
        for sign in (1, -1) if f.pair else (1,):
            ref = screen(complex(f.x, sign * y))
            color = QColor("#ffd266" if f.id == selected else "#95e4ff")
            q.save()
            q.translate(screen(complex(c.real, sign * c.imag)))
            q.rotate(sign * degrees(f.toe))
            q.setPen(QPen(color, 1.25))
            q.setBrush(QColor(34, 76, 97, 175))

            def capsule(length, width, radius):
                q.drawRoundedRect(
                    QRectF(
                        -length * scale / 2,
                        -width * scale / 2,
                        length * scale,
                        width * scale,
                    ),
                    radius * scale,
                    radius * scale,
                )

            capsule(f.length, f.width, f.radius)
            q.setBrush(QColor("#142534"))
            capsule(f.length * 0.86, f.width * 0.4, f.width * 0.2)
            q.restore()
            if guides and f.pair:
                # Clip nearly parallel rays before handing coordinates to Qt.
                distance = min(
                    f.convergence(board) or float("inf"),
                    board.length + 10000 / max(scale, 0.001),
                )
                end = screen(complex(f.x + distance, sign * (y - distance * tan(f.toe))))
                q.setPen(QPen(color, 1, Qt.DashLine))
                q.drawLine(ref, end)
            q.setPen(Qt.NoPen)
            q.setBrush(color)
            q.drawEllipse(ref, 2.0, 2.0)
    q.restore()


class Preview(QWidget):
    """A fixed-scale tail preview lets the user see staged edits before applying."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.setMinimumSize(330, 260)

    def paintEvent(self, event):
        d = self.dialog
        b = d.editor.board
        q = QPainter(self)
        q.fillRect(self.rect(), QColor("#0e1d29"))
        q.setRenderHint(QPainter.Antialiasing)
        span = min(b.length, max([540] + [f.x + f.length for f in d.groups]))
        edge = [complex(x, half_width(b, x)) for x in (span * i / 160 for i in range(161))]
        s = min(
            (self.width() - 28) / span,
            (self.height() - 24) / max(1, 2 * max(p.imag for p in edge)),
        )

        def screen(p):
            return QPointF(14 + s * p.real, self.height() / 2 - s * p.imag)

        q.setPen(QPen(QColor("#476179"), 1, Qt.DashLine))
        q.drawLine(screen(0j), screen(complex(span, 0)))
        path = QPainterPath(screen(edge[0]))
        for p in edge + [a.conjugate() for a in reversed(edge)]:
            path.lineTo(screen(p))
        q.setPen(QPen(QColor("#77adbb"), 1.4))
        q.drawPath(path)
        draw_boxes(
            q,
            b,
            d.groups,
            screen,
            s,
            d.guides.isChecked(),
            d.current.id if d.current else None,
        )
        q.end()


TOE_FIELDS = ("toe", "fin_length", "shift", "convergence")


class FinDialog(QDialog):
    """Stage group changes locally. Cancel discards the entire editing session."""

    def __init__(self, editor):
        super().__init__(editor)
        self.setWindowTitle("Fin boxes   /   Top view")
        self.editor = editor
        self.groups = list(editor.board.fin_boxes)
        self.invalid_field = False
        self.index = -1
        layout = QVBoxLayout(self)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.pick = QComboBox()
        self.pick.setMinimumWidth(210)
        self.pick.activated.connect(self.select)
        actions.addWidget(self.pick, 1)
        self.adders = []
        for label, pair in [("+ Centre", False), ("+ Side pair", True)]:
            btn = QPushButton(label)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda _, p=pair: self.add(p))
            actions.addWidget(btn)
            self.adders.append(btn)
        self.remove = QPushButton("Remove")
        self.remove.setAutoDefault(False)
        self.remove.clicked.connect(self.delete)
        actions.addWidget(self.remove)
        body = QHBoxLayout()
        layout.addLayout(body)
        self.panel = QWidget()
        body.addWidget(self.panel)
        form = QFormLayout(self.panel)
        form.setContentsMargins(0, 8, 12, 0)
        self.fields = {}
        u = editor.prefs.units.symbol
        self.heading = QLabel()
        self.heading.setObjectName("heading")
        form.addRow(self.heading)
        self.rail = QCheckBox("Lock distance from rail")
        self.rail.clicked.connect(self.toggle_rail)
        self.offset_label = QLabel()
        for key, label in [
            ("name", "Name"),
            (
                "x",
                "Tail along stringer" if editor.prefs.along_stringer else "Tail, projected",
            ),
            ("offset", self.offset_label),
            ("toe", "Toe-in (°)"),
            ("fin_length", "Toe measurement length"),
            ("shift", "Toe over length"),
            ("convergence", "Convergence from ref."),
            ("length", "Box length"),
            ("width", "Width"),
            ("height", "Depth"),
            ("radius", "Corner radius"),
            ("dx", "Local X adjustment"),
            ("dy", "Local Y adjustment"),
        ]:
            if key == "offset":
                form.addRow(self.rail)
            field = QLineEdit()
            field.setMinimumWidth(128)
            self.fields[key] = field
            if key == "convergence":
                row = QHBoxLayout()
                row.addWidget(field)
                self.convergence_feet = QLabel()
                row.addWidget(self.convergence_feet)
                form.addRow(label, row)
            else:
                form.addRow(label, field)
            field.textEdited.connect(lambda _, k=key: self.edit(k))
        right = QVBoxLayout()
        body.addLayout(right, 1)
        self.visible = QCheckBox("Show boxes in Top")
        self.visible.setChecked(editor.prefs.show_fins)
        self.guides = QCheckBox("Show convergence guides")
        self.guides.setChecked(editor.prefs.fin_guides)
        self.preview = Preview(self)
        self.guides.toggled.connect(self.preview.update)
        right.addWidget(self.preview, 1)
        right.addWidget(QLabel(f"Lengths in {u}   ·   Style 3 / Futures (assumed)"))
        self.cant = QLabel()
        right.addWidget(self.cant)
        right.addWidget(self.visible)
        right.addWidget(self.guides)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(35)
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.select(0)

    @property
    def current(self):
        return self.groups[self.index] if self.index >= 0 else None

    def select(self, index):
        """Refresh controls without writing rounded display readings to the model."""
        self.index = min(index, len(self.groups) - 1)
        self.pick.clear()
        for i, f in enumerate(self.groups):
            self.pick.addItem(f"{i + 1}   {f.name}   ·   {'Pair' if f.pair else 'Centre'}")
        self.pick.setCurrentIndex(self.index)
        f = self.current
        self.panel.setEnabled(bool(f))
        self.highlight_toe("toe" if f and f.pair else "fin_length")
        self.remove.setEnabled(bool(f))
        self.heading.setText("REFERENCE & FOOTPRINT")
        self.cant.setText("")
        if f:
            self.rail.setEnabled(f.pair)
            self.rail.setChecked(f.rail)
            self.cant.setText(
                "Left and right   ·   Built-in cant" if f.pair else "Centre   ·   Zero cant"
            )
            for k in ("offset", "dy", "toe", "shift", "convergence"):
                self.fields[k].setEnabled(f.pair)
        self.sync()

    def highlight_toe(self, active):
        """Keep linked readings editable while emphasising the last input."""
        for key in TOE_FIELDS:
            muted = key != active
            self.fields[key].setStyleSheet("QLineEdit:enabled { color: #99adbb; }" if muted else "")

    def sync(self, skip=None):
        """Update all dependent readings except the field currently being typed."""
        f = self.current
        e = self.editor
        self.offset_label.setText("In from rail" if f and f.rail else "Out from stringer")
        if f:
            readings = {
                "x": e.display_x(f.x),
                "shift": f.fin_length * tan(f.toe),
                "convergence": f.convergence(e.board),
            }
        distance = readings["convergence"] if f and f.pair else None
        self.convergence_feet.setText(
            f"({e.prefs.units.feet_inches(distance)})" if distance is not None else ""
        )
        for k, field in self.fields.items():
            if k == skip:
                continue
            if not f:
                text = ""
            elif k == "name":
                text = f.name
            elif k == "toe":
                text = f"{degrees(f.toe):.6f}".rstrip("0").rstrip(".")
            elif k == "convergence" and not f.toe:
                text = "Parallel"
            else:
                text = e.prefs.units.show(readings[k] if k in readings else getattr(f, k), True)
            field.setText(text)
        self.preview.update()
        self.check()

    def check(self, error=None):
        warning = None
        if not error:
            try:
                for f in self.groups:
                    f.surface(self.editor.board)
                    if f.overhangs(self.editor.board):
                        warning = f"{f.name} extends beyond the outline. Check its position and dimensions."
            except ValueError as exc:
                error = str(exc)
        self.status.setStyleSheet("color:#ffba83" if error or warning else "color:#83acbf")
        self.status.setText(
            error
            or warning
            or (
                "Edit any toe reading to update the linked values. Zero toe gives parallel fins."
                if self.groups
                else "Add a centre box or a side pair to get started."
            )
        )
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(not error)
        for btn in self.adders:
            btn.setEnabled(not error)
        self.pick.setEnabled(not error or self.current is None or not self.invalid_field)

    def edit(self, key):
        """Last edited toe reading sets the angle. Moving a box keeps that angle."""
        f = self.current
        e = self.editor
        if key in TOE_FIELDS:
            self.highlight_toe(key)
        text = self.fields[key].text()
        try:
            if key == "name":
                new = replace(f, name=text)
            elif key == "toe":
                new = replace(f, toe=radians(float(text)))
            else:
                v = e.prefs.units.read(text)
                if key == "convergence":
                    if v <= 0:
                        raise ValueError(
                            "Use a positive distance or enter zero toe for parallel fins."
                        )
                    new = replace(f, toe=atan(f.lateral(e.board) / v))
                elif key == "shift":
                    new = replace(f, toe=atan(v / f.fin_length))
                elif key == "x":
                    if not 0 <= v <= e.display_x(e.board.length):
                        raise ValueError("Reference must lie between tail and nose.")
                    new = replace(f, x=e.projected_x(v))
                else:
                    new = replace(f, **{key: v})
            new.validate()
        except (ValueError, OverflowError) as exc:
            self.invalid_field = True
            self.check(str(exc) if "float" not in str(exc) else "Enter a number.")
            return
        self.groups[self.index] = new
        self.invalid_field = False
        if key == "name":
            self.pick.setItemText(
                self.index,
                f"{self.index + 1}   {new.name}   ·   {'Pair' if f.pair else 'Centre'}",
            )
        self.sync(key)

    def toggle_rail(self, on):
        f = self.current
        self.groups[self.index] = replace(
            f, rail=on, offset=half_width(self.editor.board, f.x) - f.offset
        )
        self.invalid_field = False
        self.sync()

    def add(self, pair):
        f = starter(self.editor.board, pair)
        # Stagger additional groups so the user can see each one immediately.
        count = sum(g.pair == pair for g in self.groups)
        if count:
            f = replace(
                f,
                name=("Side pair " if pair else "Centre ") + str(count + 1),
                x=min(self.editor.board.length * 0.8, f.x + count * 170),
            )
        self.groups.append(f)
        self.select(len(self.groups) - 1)

    def delete(self):
        del self.groups[self.index]
        self.invalid_field = False
        self.select(self.index)


def manage(editor):
    """Commit the entire hardware change in one undo step, without a curve ghost."""
    dialog = FinDialog(editor)
    if dialog.exec():
        editor.prefs.show_fins = dialog.visible.isChecked()
        editor.prefs.fin_guides = dialog.guides.isChecked()
        if editor.settings is not None:
            editor.settings.setValue("showFins", editor.prefs.show_fins)
            editor.settings.setValue("finGuides", editor.prefs.fin_guides)
        editor.app.editing.update_fin_boxes(dialog.groups)
        editor.views[TOP].update()
