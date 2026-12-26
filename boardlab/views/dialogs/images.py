"""Non-modal image controls. Original decoded images live only in the Qt session."""

from functools import partial
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from boardlab.model.entities import SECTION, SIDE, TOP
from boardlab.views.image_layer import decode
from boardlab.views.palette import AXES
from boardlab.views.widgets import button, label


def toggle_shortcut(parent, model):
    shortcut = QShortcut(QKeySequence("Ctrl+Space"), parent, activated=model.toggle)
    shortcut.setAutoRepeat(False)
    return shortcut


class ImageTools:
    def __init__(self, editor):
        self.editor = editor
        self.model = editor.app.images
        self.pixels = {}
        self.dialog = None
        self.button = button("Images…", self.open)
        self.button.setToolTip("Image underlays • Ctrl+Space to toggle")
        self.shortcut = toggle_shortcut(editor, self.model)

    def open(self):
        self.editor.guide_tools.close()
        if self.dialog is None:
            self.dialog = ImageDialog(self)
        self.dialog.refresh()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def load(self, view, path):
        path = Path(path)
        image = decode(path)
        self.editor.cancel()
        self.pixels[view] = image
        self.model.install(
            view, path, image.width() / image.height(), self.editor.board, self.editor.station
        )
        self.focus(view)

    def focus(self, view):
        self.editor.activateWindow()
        self.editor.views[view].setFocus()

    def refresh(self):
        for view in list(self.pixels):
            if view not in self.model.layers:
                del self.pixels[view]
        visible = any(self.model.displayed(v) for v in self.model.layers)
        self.button.setStyleSheet("color:#63e7d1" if visible else "")
        if self.dialog:
            self.dialog.refresh()
        for view, canvas in self.editor.views.items():
            if self.model.active != view and not canvas.drag:
                canvas.unsetCursor()
            canvas.update()


class ImageDialog(QDialog):
    def __init__(self, tools):
        super().__init__(tools.editor, Qt.Tool)
        self.tools = tools
        self.model = tools.model
        self.current = TOP
        self.setWindowTitle("Image underlays")
        layout = QVBoxLayout(self)
        layout.setSpacing(9)
        header = QHBoxLayout()
        header.addWidget(label("REFERENCE IMAGES", "heading"))
        header.addStretch()
        self.master = QCheckBox("Show images   Ctrl+Space")
        self.master.clicked.connect(lambda: self.model.toggle())
        header.addWidget(self.master)
        layout.addLayout(header)
        grid = QGridLayout()
        layout.addLayout(grid)
        self.rows = {}
        for row, view in enumerate((TOP, SECTION, SIDE)):
            select = button(view, partial(self.select, view))
            name = label("")
            name.setFixedWidth(148)
            visible = QCheckBox("Show")
            visible.clicked[bool].connect(partial(self.model.show, view))
            load = button("Load…", partial(self.choose, view))
            remove = button("Remove", partial(self.model.remove, view))
            self.rows[view] = (select, name, visible, load, remove)
            for col, w in enumerate(self.rows[view]):
                grid.addWidget(w, row, col)
        self.panel = QWidget()
        layout.addWidget(self.panel)
        controls = QGridLayout(self.panel)
        controls.setContentsMargins(0, 6, 0, 4)
        self.title = label("", "heading")
        controls.addWidget(self.title, 0, 0, 1, 2)
        self.edit = QCheckBox("Edit on canvas")
        self.edit.clicked[bool].connect(self.editing)
        controls.addWidget(self.edit, 0, 2, 1, 2)
        self.fields = {}
        for i, (field, title) in enumerate(
            (
                ("x", ""),
                ("y", ""),
                ("width", "Width"),
                ("height", "Height"),
                ("opacity", "Opacity"),
                ("angle", "Rotation"),
            )
        ):
            caption = label(title)
            spin = QDoubleSpinBox()
            spin.setKeyboardTracking(False)
            spin.setRange(-1000000, 1000000)
            spin.setDecimals(3)
            if field in ("width", "height"):
                spin.setMinimum(0.001)
            if field == "opacity":
                spin.setRange(0, 100)
                spin.setDecimals(1)
                spin.setSuffix(" %")
            if field == "angle":
                spin.setRange(-360, 360)
                spin.setDecimals(2)
                spin.setSingleStep(0.1)
                spin.setSuffix("°")
            spin.valueChanged.connect(partial(self.adjust, field))
            row, col = 1 + i // 2, 2 * (i % 2)
            controls.addWidget(caption, row, col)
            controls.addWidget(spin, row, col + 1)
            self.fields[field] = caption, spin
        self.lock = QCheckBox("Link width and height")
        self.lock.clicked[bool].connect(partial(self.adjust, "locked"))
        controls.addWidget(self.lock, 4, 0, 1, 2)
        controls.addWidget(button("Reset placement", self.reset_pose), 4, 2, 1, 2)
        arrows = QHBoxLayout()
        controls.addLayout(arrows, 5, 0, 1, 4)
        arrows.addWidget(label("Nudge"))
        self.arrows = {}
        for glyph, delta in (("←", -1), ("→", 1), ("↑", 1j), ("↓", -1j)):
            key = button(glyph, partial(self.nudge, delta))
            key.setAutoRepeat(True)
            key.setAutoRepeatInterval(45)
            arrows.addWidget(key)
            self.arrows[delta] = key
        hint = label(
            "Drag to move  ·  Corner to scale  ·  Edge to stretch\nArrows nudge  ·  Ctrl fine  ·  Shift coarse  ·  Esc ends editing"
        )
        layout.addWidget(hint)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.clear = button("Remove all", self.model.remove)
        footer.addWidget(self.clear)
        footer.addStretch()
        footer.addWidget(button("Done", self.accept))
        for w in self.findChildren(QPushButton):
            w.setAutoDefault(False)
        self.finished.connect(lambda _: self.model.edit(None))
        self.refresh()

    def reject(self):
        if self.model.active:
            self.model.escape()
        else:
            super().reject()

    def closeEvent(self, event):
        self.model.edit(None)
        super().closeEvent(event)

    def choose(self, view):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Load " + view + " image",
            "",
            "Images (*.webp *.png *.jpg *.jpeg *.bmp *.tif *.tiff);;All files (*)",
        )
        if path:
            try:
                self.tools.load(view, path)
            except ValueError as exc:
                QMessageBox.warning(self, "Cannot load image", str(exc))

    def select(self, view):
        self.current = view
        self.editing(self.model.displayed(view))

    def editing(self, on):
        if on:
            self.tools.editor.cancel()
        self.model.edit(self.current if on else None)
        if on:
            self.tools.focus(self.current)

    def nudge(self, delta):
        mods = QApplication.keyboardModifiers()
        step = 0.1 if mods & Qt.ControlModifier else 10 if mods & Qt.ShiftModifier else 1
        if self.model.active != self.current:
            self.editing(True)
        self.model.nudge(step * delta)

    def reset_pose(self):
        editor = self.tools.editor
        self.model.reset(self.current, editor.board, editor.station)

    def adjust(self, field, value):
        if field in ("x", "y", "width", "height"):
            value *= self.tools.editor.prefs.units.factor
        elif field == "opacity":
            value /= 100
        self.model.adjust(self.current, field, value)

    def refresh(self):
        m = self.model
        if m.active:
            self.current = m.active
        self.master.setChecked(m.enabled)
        self.master.setEnabled(bool(m.layers))
        self.clear.setEnabled(bool(m.layers))
        for view, (select, name, visible, load, remove) in self.rows.items():
            layer = m.layers.get(view)
            select.setStyleSheet(
                "border:1px solid #63e7d1; color:#63e7d1" if view == self.current else ""
            )
            name.setText(
                name.fontMetrics().elidedText(layer.path.name, Qt.ElideMiddle, 145)
                if layer
                else "No image"
            )
            name.setToolTip(str(layer.path) if layer else "")
            visible.setChecked(bool(layer and layer.visible))
            visible.setEnabled(bool(layer))
            remove.setEnabled(bool(layer))
        view = self.current
        layer = m.layers.get(view)
        self.panel.setEnabled(bool(layer))
        self.title.setText(view.upper() + "  /  IMAGE PLACEMENT")
        self.edit.setChecked(view == m.active)
        self.edit.setEnabled(m.displayed(view))
        for key in self.arrows.values():
            key.setEnabled(m.displayed(view))
        self.lock.setChecked(bool(layer and layer.locked))
        units = self.tools.editor.prefs.units
        p = layer.pose if layer else None
        values = (
            dict(
                x=p.center.real,
                y=p.center.imag,
                width=p.width,
                height=p.height,
                opacity=layer.opacity * 100,
                angle=p.angle,
            )
            if layer
            else {}
        )
        for field, (caption, spin) in self.fields.items():
            with QSignalBlocker(spin):
                value = values.get(field, 0)
                if field == "angle":
                    caption.setVisible(view == SIDE)
                    spin.setVisible(view == SIDE)
                elif field != "opacity":
                    if field in ("x", "y"):
                        caption.setText("Centre " + AXES[view][0 if field == "x" else 1])
                    spin.setSuffix(" " + units.symbol)
                    spin.setDecimals(3 if units.factor == 1 else 5)
                    spin.setSingleStep(1 / units.factor)
                    value /= units.factor
                spin.setValue(value)
