"""One modal comparison of proposed sizes. Only Apply changes the document."""

from math import ceil

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QGridLayout,
    QLabel,
    QMessageBox,
    QPushButton,
)

from boardlab.model.measurements import stringer


class LengthSpin(QAbstractSpinBox):
    """Keep the precise target in mm, formatting only the editable display."""

    changed = Signal(float)

    def __init__(self, units, low, high):
        super().__init__()
        self.units = units
        self.low, self.high = low, high
        self.mm = 0
        self.valid = True
        self.increment = (1.0, 1.0, 0.05 * 25.4, 25.4 / units.denominator)[units.kind]
        self.setMinimumWidth(132)
        self.setToolTip(
            "Enter a length in " + units.symbol + " or use feet and inches, e.g. 6′ 5 3/4″"
        )
        self.lineEdit().textEdited.connect(self.read_target)
        self.editingFinished.connect(self.format_target)

    def read_target(self, text):
        try:
            mm = self.units.read_length(text)
            self.valid = self.low <= mm <= self.high
        except (OverflowError, ValueError):
            self.valid = False
        if self.valid:
            self.mm = mm
        self.changed.emit(self.mm)

    def format_target(self):
        if self.valid:
            self.lineEdit().setText(self.units.show(self.mm, True))

    def display(self, mm):
        self.mm, self.valid = mm, True
        self.format_target()

    def stepEnabled(self):
        flags = self.StepEnabledFlag.StepNone
        if self.mm < self.high:
            flags |= self.StepEnabledFlag.StepUpEnabled
        if self.mm > self.low:
            flags |= self.StepEnabledFlag.StepDownEnabled
        return flags

    def stepBy(self, steps):
        self.display(min(self.high, max(self.low, self.mm + steps * self.increment)))
        self.changed.emit(self.mm)
        self.selectAll()


class ScaleDialog(QDialog):
    """Preview relative working size and absolute ghost size independently."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setWindowTitle("Scale board and ghost")
        grid = QGridLayout(self)
        grid.setSpacing(10)
        self.percent = {}
        self.lengths = {}
        self.apply_button = None
        self.basis = "along stringer" if editor.prefs.along_stringer else "projected"
        grid.addWidget(QLabel("Uniform scale   ·   X, Y and Z"), 0, 0, 1, 5)
        grid.addWidget(QLabel("Scale"), 1, 1)
        grid.addWidget(QLabel(f"Length ({editor.prefs.units.symbol})"), 1, 2)
        grid.addWidget(QLabel(self.basis.capitalize()), 1, 3)
        g = editor.ghost
        self.board_factor = self.add_row(grid, 2, "Board", editor.board, 100)
        self.ghost_factor = self.add_row(grid, 5, "Ghost", g.board, g.percent)
        self.board_length = self.lengths["Board"]
        self.ghost_length = self.lengths["Ghost"]
        note = QLabel(
            "Gold lines preview the working board. Ghost uses the loaded file.\n"
            "Ctrl+Z undoes the board change only."
        )
        grid.addWidget(note, 8, 0, 1, 5)
        if editor.board.fin_boxes:
            warning = QLabel(
                "Fin-box positions and dimensions also scale.\nCheck hardware fit before machining."
            )
            warning.setStyleSheet("color:#ffd266")
            grid.addWidget(warning, 9, 0, 1, 5)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.Ok)
        self.apply_button.setText("Apply")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        grid.addWidget(buttons, 10, 0, 1, 5)

    def add_row(self, grid, row, name, source, percent):
        u = self.editor.prefs.units
        base = 1.0
        if source is not None:
            base = stringer(source).length if self.editor.prefs.along_stringer else source.length
        spin = QDoubleSpinBox()
        spin.setAccessibleName("Scale " + name)
        spin.setDecimals(2)
        spin.setRange(max(0.01, ceil(10000 / source.length) / 100) if source else 0.01, 1000)
        spin.setSingleStep(0.1)
        spin.setSuffix(" %")
        spin.setValue(percent)
        self.percent[name] = percent
        target = LengthSpin(u, base * spin.minimum() / 100, base * 10)
        self.lengths[name] = target
        target.setAccessibleName(name + " target length")
        feet = QLabel()
        reset = QPushButton("Reset")
        reset.setAccessibleName("Reset " + name + " scale")
        reset.setAutoDefault(False)
        reset.setToolTip(
            "Restore current board size" if name == "Board" else "Restore original file size"
        )
        for col, widget in enumerate((QLabel(name), spin, target, feet, reset)):
            grid.addWidget(widget, row, col)
        info = QLabel()
        grid.addWidget(info, row + 1, 0, 1, 5)
        if source is None:
            for widget in (spin, target, reset):
                widget.setEnabled(False)
            info.setText("Load a ghost to enable this control.")
            return spin
        try:
            d = source.dimensions()
        except (ValueError, ArithmeticError):
            d = None

        def sync(pct, from_length=False):
            # Never feed the two-decimal percentage back into an exact length.
            self.percent[name] = pct
            k = pct / 100
            if from_length:
                with QSignalBlocker(spin):
                    spin.setValue(pct)
            else:
                target.display(base * k)
            feet.setText(f"({u.feet_inches(target.mm)})")
            info.clear()
            if d:
                info.setText(
                    f"Width   {u.show(d.width * k, True)} {u.symbol}"
                    f"     Thickness   {u.show(d.thickness * k, True)} {u.symbol}"
                    f"     Volume   {d.litres * k**3:.2f} L"
                )
            if self.apply_button is not None:
                self.preview()

        def length_changed(mm):
            if target.valid:
                sync(mm / base * 100, True)
            else:
                feet.clear()
                info.setText(
                    f"Enter a length from {u.show(target.low, True)} to "
                    f"{u.show(target.high, True)} {u.symbol}."
                )
                self.preview()

        def reset_row():
            with QSignalBlocker(spin):
                spin.setValue(100)
            sync(100)

        reset.clicked.connect(reset_row)
        target.changed.connect(length_changed)
        spin.valueChanged.connect(sync)
        sync(percent)
        return spin

    def preview(self):
        self.apply_button.setEnabled(all(t.valid for t in self.lengths.values()))
        self.editor.app.preview_scale(self.percent["Board"], self.percent["Ghost"])

    def done(self, result):
        e = self.editor
        if result == QDialog.Accepted:
            try:
                self.board_factor.interpretText()
                self.ghost_factor.interpretText()
                if not self.apply_button.isEnabled():
                    return
                e.app.scale(self.percent["Board"], self.percent["Ghost"])
            except (ValueError, ArithmeticError) as exc:
                QMessageBox.warning(self, "Cannot scale", str(exc))
                return
        e.app.clear_scale_preview()
        super().done(result)
