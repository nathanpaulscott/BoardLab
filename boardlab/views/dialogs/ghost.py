"""Toolbar, shortcuts and settings for the comparison board."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from boardlab.model.entities import SIDE, TOP


class GhostTools:
    """Bind Space, the toolbar indicator and the modal settings dialog."""

    def __init__(self, editor):
        self.editor = editor
        self.button = QPushButton("Ghost…")
        self.button.clicked.connect(self.settings)
        self.button.setToolTip("Load a comparison board or adjust its display")
        self.shortcut = QShortcut(QKeySequence("Space"), editor)
        self.shortcut.setAutoRepeat(False)
        self.shortcut.setEnabled(False)
        self.shortcut.activated.connect(editor.ghost.toggle)

    def settings(self):
        dialog = GhostDialog(self.editor.ghost, self.editor)
        dialog.exec()
        dialog.deleteLater()

    def refresh(self):
        g = self.editor.ghost
        self.shortcut.setEnabled(g.board is not None)
        if g.board is None:
            self.button.setStyleSheet("")
            self.button.setToolTip("Load a comparison board or adjust its display")
        else:
            state = "Visible" if g.visible else "Hidden"
            self.button.setToolTip(f"{g.path.name} • {state} • Space to toggle")
            self.button.setStyleSheet("color:#63e7d1" if g.visible else "")
        for canvas in self.editor.views.values():
            if not g.visible:
                canvas.ghost_paths.clear()
            canvas.update()


class GhostDialog(QDialog):
    """Preview pitch in Side and apply other display changes immediately."""

    def __init__(self, ghost, parent=None):
        super().__init__(parent)
        self.ghost = ghost
        self.setWindowTitle("Ghost board")
        self.setMinimumWidth(370)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        layout.addLayout(row)
        load = QPushButton("Load ghost…")
        load.clicked.connect(self.choose)
        row.addWidget(load)
        self.unload_button = QPushButton("Unload ghost")
        self.unload_button.clicked.connect(self.unload)
        row.addWidget(self.unload_button)
        self.filename = QLabel()
        self.filename.setTextFormat(Qt.PlainText)
        self.filename.setWordWrap(True)
        row.addWidget(self.filename, 1)
        self.panel = QWidget()
        layout.addWidget(self.panel)
        form = QFormLayout(self.panel)
        form.setContentsMargins(0, 4, 0, 4)
        self.show_box = QCheckBox("Show in all views   (Space in editor)")
        self.show_box.clicked.connect(ghost.toggle)
        form.addRow(self.show_box)
        self.colour = QPushButton()
        self.colour.clicked.connect(self.choose_colour)
        form.addRow("Line colour", self.colour)
        width = QDoubleSpinBox()
        width.setRange(0.1, 8)
        width.setSingleStep(0.1)
        width.setSuffix(" pt")
        width.setValue(ghost.width)
        width.valueChanged.connect(lambda v: ghost.set_style(width=v))
        form.addRow("Line width", width)
        opacity = QSpinBox()
        opacity.setRange(1, 100)
        opacity.setSuffix(" %")
        opacity.setValue(ghost.opacity)
        opacity.valueChanged.connect(lambda v: ghost.set_style(opacity=v))
        form.addRow("Opacity", opacity)
        self.angle = QDoubleSpinBox()
        self.angle.setDecimals(2)
        self.angle.setRange(-180, 180)
        self.angle.setSingleStep(0.1)
        self.angle.setSuffix("°")
        self.angle.setToolTip("Positive raises the nose about the bottom stringer at half length")
        self.angle.valueChanged.connect(ghost.preview_angle)
        form.addRow("Rotation", self.angle)
        form.addRow(QLabel("Side previews rotation. Done updates Top and Slice."))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        form.addRow(self.scroll)
        self.position = QLabel()
        form.addRow(self.position)
        reset = QPushButton("Reset position")
        reset.setToolTip("Reset XYZ offsets and rotation to zero")
        reset.clicked.connect(ghost.reset)
        reset.clicked.connect(self.populate)
        form.addRow(reset)
        hint = QLabel(
            "Drag a ghost line or click it and use the arrows.\nTop moves X and Y. Side moves X and Z."
        )
        form.addRow(hint)
        close = QPushButton("Done")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        layout.addWidget(close)
        self.populate()

    def unload(self):
        self.ghost.unload()
        self.populate()
        self.adjustSize()

    def done(self, result):
        """Esc and the window close button discard only the angle preview."""
        commit = result == QDialog.Accepted
        if commit and self.ghost.board is not None:
            self.angle.interpretText()
        try:
            self.ghost.finish_angle(commit)
        except Exception as exc:
            QMessageBox.warning(self, "Cannot rotate ghost", str(exc))
            return
        super().done(result)

    def show_position(self):
        x, y, z = self.ghost.xyz
        self.position.setText(f"Offsets (mm)    X {x:.2f}    Y {y:.2f}    Z {z:.2f}")

    def choose_colour(self):
        colour = QColorDialog.getColor(QColor(self.ghost.colour), self)
        if colour.isValid():
            self.ghost.set_style(colour=colour.name())
            self.colour.setText(colour.name())
            self.colour.setStyleSheet("border-left:24px solid " + colour.name())

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load ghost", "", "BoardLab and Shape3D (*.s3dx *.S3DX)"
        )
        if not path:
            return
        try:
            warning = self.ghost.load(path)
        except Exception as exc:
            QMessageBox.warning(self, "Cannot load ghost", str(exc))
            return
        if warning:
            QMessageBox.warning(self, "BoardLab snapshot skipped", warning)
        self.populate()
        self.adjustSize()

    def populate(self):
        g = self.ghost
        self.panel.setVisible(g.board is not None)
        self.unload_button.setVisible(g.board is not None)
        if g.board is None:
            self.filename.setToolTip("")
            self.filename.setText("No board loaded")
            return
        self.angle.blockSignals(True)
        self.angle.setValue(g.pitch.degrees)
        self.angle.blockSignals(False)
        self.filename.setText(g.path.name)
        self.filename.setToolTip(str(g.path))
        self.show_position()
        self.show_box.setChecked(g.visible)
        self.colour.setText(g.colour)
        self.colour.setStyleSheet("border-left:24px solid " + g.colour)
        panel = QWidget()
        grid = QGridLayout(panel)
        for col, text in enumerate(("Curve", "Show Top", "Show Side")):
            grid.addWidget(QLabel(text), 0, col, Qt.AlignCenter)
        for row, name in enumerate(g.board.names, 1):
            label = QLabel()
            label.setTextFormat(Qt.PlainText)
            label.setText(name)
            grid.addWidget(label, row, 0)
            for col, view in enumerate((TOP, SIDE), 1):
                box = QCheckBox()
                box.setAccessibleName(f"Show ghost {name} in {view}")
                available = g.board.projection(name, view) is not None
                box.setEnabled(available)
                box.setChecked(available and (view, name) not in g.hidden)
                box.clicked.connect(lambda on, k=(view, name): self.ghost.set_visible_curve(k, on))
                grid.addWidget(box, row, col, Qt.AlignCenter)
        self.scroll.setWidget(panel)
        self.scroll.setMinimumHeight(min(250, panel.sizeHint().height() + 8))
