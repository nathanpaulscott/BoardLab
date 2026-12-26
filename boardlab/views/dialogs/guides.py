"""Non-modal measurement editor shared by all three views."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from boardlab.controllers.events import Change
from boardlab.model.entities import SECTION, SIDE, TOP
from boardlab.model.guides import FIT_TARGETS, LOWER, UPPER, plane
from boardlab.views.dialogs.guide_fit import FitPanel
from boardlab.views.dialogs.guide_table import GuideTable
from boardlab.views.guide_layer import guide_color
from boardlab.views.widgets import button, label


class GuideTools:
    def __init__(self, editor):
        self.editor = editor
        self.button = button("Guides…", self.open)
        self.dialog = None

    def open(self):
        e = self.editor
        if e.image_tools.dialog:
            e.image_tools.dialog.close()
        e.cancel()
        if not self.dialog:
            self.dialog = GuideDialog(e)
        self.dialog.refresh()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def close(self):
        if self.dialog:
            self.dialog.close()

    def changed(self, change):
        if self.dialog and self.dialog.isVisible() and change != Change.DRAG:
            self.dialog.refresh()
        if change == Change.GUIDES:
            for c in self.editor.views.values():
                c.update()

    def escape(self):
        if not self.dialog or not self.dialog.isVisible() or self.editor.preview is not None:
            return False
        g = self.editor.app.guides
        if g.drag or g.selected or self.editor.app.fitting.preview:
            g.finish(True)
            g.selected = None
            self.dialog.invalidate()
            return True
        return False

    def undo(self, redo):
        g = self.editor.app.guides
        if self.dialog and self.dialog.isVisible() and g.recent and g.can_travel(redo):
            g.travel(redo)
        else:
            (self.editor.redo if redo else self.editor.undo).click()


class GuideDialog(QDialog):
    def __init__(self, editor):
        super().__init__(editor, Qt.Tool)
        self.editor = editor
        self.guides = editor.app.guides
        self.targets = self.guides.targets
        self.setWindowTitle("Measured guides")
        self.resize(495, 595)
        outer = QVBoxLayout(self)
        self.inputs = QWidget()
        outer.addWidget(self.inputs, 1)
        layout = QVBoxLayout(self.inputs)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabBar()
        for text in (TOP, SECTION, SIDE):
            self.tabs.addTab(text)
        self.tabs.setCurrentIndex(2)
        layout.addWidget(self.tabs)

        def row(*items):
            bar = QHBoxLayout()
            layout.addLayout(bar)
            for w in items:
                bar.addWidget(w)

        self.target = QComboBox()
        self.surface = QComboBox()
        for key in (UPPER, LOWER):
            swatch = QPixmap(12, 12)
            swatch.fill(QColor(guide_color(key)))
            self.surface.addItem(QIcon(swatch), key)
        self.station = QComboBox()
        self.caption = label("Fit curve")
        self.show_points = QCheckBox("Show")
        self.edit = QCheckBox("Edit points")
        self.edit.setChecked(True)
        row(self.caption, self.target, self.station, self.surface, self.show_points, self.edit)
        self.surface_show = {key: QCheckBox(f"Show {key}") for key in (UPPER, LOWER)}
        for key, box in self.surface_show.items():
            box.setToolTip(
                f"Show {key} crosses on the canvas. Fitting still uses the selected measurements."
            )
            box.clicked.connect(self.visible_changed)
        row(*self.surface_show.values())
        self.along = QCheckBox("X along stringer")
        self.both = QCheckBox("Fit both")
        self.both.setToolTip("Use both Upper and Lower measurements for this slice.")
        self.undo = button("Undo points", self.guides.travel)
        self.redo = button("Redo points", lambda: self.guides.travel(True))
        row(self.along, self.both, self.undo, self.redo)
        self.table = GuideTable(self)
        layout.addWidget(self.table, 1)
        row(
            button("+ Row", self.table.append_row),
            button("Paste", self.table.paste),
            button("Import CSV", lambda: self.table.csv(False)),
            button("Export CSV", lambda: self.table.csv(True)),
            button("Delete", self.table.delete_rows),
            button("Clear", lambda: self.guides.replace(self.key, ())),
        )
        self.status = label("")
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(33)
        outer.addWidget(self.status)
        self.fit = FitPanel(self)
        outer.addWidget(self.fit)
        outer.addWidget(button("Done", self.accept))
        for w in self.findChildren(QPushButton):
            w.setAutoDefault(False)
        self.tabs.currentChanged.connect(self.switch)
        self.surface.currentIndexChanged.connect(self.switch)
        self.target.currentTextChanged.connect(self.choose_target)
        self.station.activated.connect(editor.set_station)
        self.show_points.clicked.connect(self.visible_changed)
        self.edit.clicked.connect(self.visible_changed)
        self.along.toggled.connect(self.change_ruler)
        self.both.toggled.connect(self.invalidate)
        self.finished.connect(self.done_editing)

    @property
    def units(self):
        return self.guides.units.get(self.guides.ref(self.key), self.editor.prefs.units)

    @property
    def key(self):
        return (TOP, self.surface.currentText(), SIDE)[self.tabs.currentIndex()]

    def choose_key(self, key):
        if key != self.key:
            with QSignalBlocker(self.tabs), QSignalBlocker(self.surface):
                self.tabs.setCurrentIndex((TOP, SECTION, SIDE).index(plane(key)))
                if key in (UPPER, LOWER):
                    self.surface.setCurrentText(key)
            self.switch()

    def switch(self):
        self.guides.selected = None
        self.table.setCurrentCell(-1, -1)
        self.table.clearSelection()
        self.invalidate()

    def choose_target(self, name):
        self.guides.select_target(self.key, name)

    def ruler_choice(self, along):
        """Make the physical consequence of each choice explicit before editing."""
        box = QMessageBox(self)
        box.setWindowTitle("Change X measurement convention")
        box.setIcon(QMessageBox.Question)
        basis = "along the bottom stringer" if along else "as a straight distance"
        box.setText(f"Measure {self.key} X {basis}?")
        box.setInformativeText(
            "Choose “Recalculate X values” to keep the crosses in place and convert the readings.\n\n"
            "Choose “Keep X values” to preserve the readings and move the crosses. "
            "Use this to correct the ruler after importing measurements."
        )
        convert = box.addButton("Recalculate X values", QMessageBox.AcceptRole)
        keep = box.addButton("Keep X values", QMessageBox.ActionRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(convert)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() == convert:
            return "convert"
        if box.clickedButton() == keep:
            return "keep"
        return None

    def change_ruler(self, along):
        key = self.key
        if key not in (TOP, SIDE):
            return
        choice = self.ruler_choice(along) if self.guides.points(key) else "convert"
        if choice:
            try:
                self.guides.change_ruler(key, along, keep_values=choice == "keep")
            except ValueError as exc:
                QMessageBox.warning(self, "Cannot change X convention", str(exc))
        with QSignalBlocker(self.along):
            self.along.setChecked(self.guides.along[self.guides.ref(key)])

    def visible_changed(self):
        controls = (
            self.surface_show if self.key in self.surface_show else {self.key: self.show_points}
        )
        for key, box in controls.items():
            if box.isChecked():
                self.guides.hidden.discard(key)
            else:
                self.guides.hidden.add(key)
        self.guides.selected = None
        self.repaint_views()

    def repaint_views(self):
        for canvas in self.editor.views.values():
            canvas.update()

    def set_fitting(self, busy):
        """Block edits in both windows while leaving progress and cancellation live."""
        self.editor.setEnabled(not busy)
        # Qt disables its child tool windows too. Keep this window interactive
        # so the user can cancel or close it, with the input area still locked.
        self.setEnabled(True)
        self.inputs.setEnabled(not busy)

    def invalidate(self):
        self.fit.discard()
        self.refresh()

    def refresh(self):
        self.table.notice.stop()
        view = plane(self.key)
        b = self.editor.board
        section = view == SECTION
        self.show_points.setVisible(not section)
        self.show_points.setChecked(view not in self.guides.hidden)
        for key, box in self.surface_show.items():
            box.setVisible(section)
            box.setChecked(key not in self.guides.hidden)
        with QSignalBlocker(self.along):
            self.along.setChecked(self.guides.along.get(self.guides.ref(self.key), False))
        self.along.setVisible(not section)
        self.both.setVisible(section)
        self.surface.setVisible(section)
        self.station.setVisible(section)
        self.target.setVisible(not section)
        self.caption.setText("Slice" if section else "Fit curve")
        if section:
            with QSignalBlocker(self.station):
                self.station.clear()
                self.station.addItems(
                    [
                        f"{i + 1} · {self.units.show(s.x, True)} {self.units.symbol}"
                        for i, s in enumerate(b.slices)
                    ]
                )
                self.station.setCurrentIndex(self.editor.station)
        else:
            with QSignalBlocker(self.target):
                self.target.clear()
                self.target.addItems(FIT_TARGETS[view])
                self.target.setCurrentText(self.targets[view])
                self.targets[view] = self.target.currentText()
        self.undo.setEnabled(self.guides.can_travel())
        self.redo.setEnabled(self.guides.can_travel(True))
        self.table.render(self.fit.refresh())
        self.show_hint()
        self.repaint_views()

    def show_hint(self):
        self.status.setText(
            ("Red marks the shared maximum Y. " if self.key in (UPPER, LOWER) else "")
            + "Click the view or enter a value, min or max. Tab for a suggestion. "
            "CSV covers all populated sets. Paste replaces this set."
        )

    def done_editing(self):
        self.guides.finish(True)
        self.guides.selected = None
        self.fit.discard()
        self.repaint_views()
