"""Editable coordinate pairs and spreadsheet/CSV interchange."""

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHeaderView,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
)

from boardlab.model.guide_sampling import ordinate
from boardlab.model.guides import AXES, LOWER, UPPER
from boardlab.views.dialogs.guide_entry import GuideEntry
from boardlab.views.file_menu import write_file
from boardlab.views.guide_layer import anchor_color


class MeasurementItem(QTableWidgetItem):
    """Carry the source index and full-precision value through Qt's row moves."""

    source: int
    number: float | None

    def __lt__(self, other):
        if self.number is not None and other.number is not None and self.number != other.number:
            return self.number < other.number
        # Qt reverses the comparison for descending order. Keep missing values
        # last and break ties in input order, including the final entry row.
        descending = (
            self.tableWidget().horizontalHeader().sortIndicatorOrder() == Qt.DescendingOrder
        )
        if self.number != other.number:
            return self.number is None if descending else other.number is None
        return self.source > other.source if descending else self.source < other.source


class GuideTable(QTableWidget):
    def __init__(self, dialog):
        super().__init__(0, 3)
        self.d = dialog
        self._sorts = {}
        self.first_mm = None
        self.setItemDelegate(GuideEntry(self))
        self.cellClicked.connect(self.edit_entry)
        self.notice = QTimer(self, singleShot=True, interval=3500)
        self.notice.timeout.connect(dialog.show_hint)
        self._key = None
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.verticalHeader().setDefaultSectionSize(24)
        self.setMinimumHeight(125)
        self.cellChanged.connect(self.commit)
        self.currentCellChanged.connect(self.highlight)

    def convert(self, p, inward=False):
        return self.d.guides.convert(self.d.key, p, self.d.along.isChecked(), inward)

    def edit_entry(self, row, col):
        if row == self.rowCount() - 1 and col < 2 and self.state() != self.State.EditingState:
            self.editItem(self.item(row, col))

    def first_coordinate(self, text):
        """Resolve shortcuts before display rounding or ruler conversion."""
        d = self.d
        word = text.casefold()
        if word == "min":
            return 0.0
        if word == "max":
            anchor = d.guides.endpoint(d.key, float("inf"))
            return anchor.real if anchor is not None else d.editor.board.length
        return self.convert(complex(d.units.read(text), 0), inward=True).real

    def suggestion(self):
        if self.first_mm is None:
            return None
        d = self.d
        edge = d.guides.endpoint(d.key, self.first_mm)
        if edge is not None:
            return edge.imag
        return ordinate(
            d.editor.board, d.key, d.target.currentText(), d.editor.station, self.first_mm
        )

    def append_row(self):
        self.setCurrentCell(self.rowCount() - 1, 0)
        self.editItem(self.currentItem())

    def render(self, errors):
        """Populate in measurement order, then let Qt sort complete rows."""
        d = self.d
        self.first_mm = None
        pts = d.guides.points(d.key)
        shared = d.guides.shared() if d.key in (UPPER, LOWER) else None
        a, b = AXES[d.key]
        with QSignalBlocker(self):
            header = self.horizontalHeader()
            self.setSortingEnabled(False)
            ref = d.guides.ref(d.key) if d.key not in (UPPER, LOWER) else d.key
            if self._key != ref:
                if self._key is not None:
                    self._sorts[self._key] = (
                        header.sortIndicatorSection(),
                        header.sortIndicatorOrder(),
                    )
                self._key = ref
                header.setSortIndicator(*self._sorts.get(ref, (-1, Qt.AscendingOrder)))
            self.setHorizontalHeaderLabels(
                [a + " (" + d.units.symbol + ")", b + " (" + d.units.symbol + ")", "Error (mm)"]
            )
            self.setRowCount(len(pts) + 1)
            bold = self.font()
            bold.setBold(True)
            for i in range(len(pts) + 1):
                p = self.convert(pts[i]) if i < len(pts) else None
                locked = p is not None and d.guides.locked(d.key, pts[i])
                ink = anchor_color(d.guides, d.key, pts[i], shared) if p is not None else None
                values = [None, None] if p is None else [p.real, p.imag]
                values.append(float(errors[i]) if i < len(errors) else None)
                for j, number in enumerate(values):
                    item = self.item(i, j)
                    if item is None:
                        item = MeasurementItem()
                        self.setItem(i, j, item)
                    item.setForeground(QBrush(QColor(ink)) if ink else QBrush())
                    item.setData(Qt.FontRole, bold if ink else None)
                    item.setFlags(
                        item.flags() & ~Qt.ItemIsEditable
                        if locked or j == 2
                        else item.flags() | Qt.ItemIsEditable
                    )
                    item.setToolTip(
                        "Drag this endpoint into the interior to unlock it, or delete the row."
                        if locked
                        else ""
                    )
                    item.source = i
                    item.number = number
                    s = ""
                    if number is not None:
                        s = f"{number:.3f}" if j == 2 else d.units.show(number, True)
                    if item.text() != s:
                        item.setText(s)
            sel = d.guides.selected
            if sel and sel[0] == d.key:
                self.setCurrentCell(sel[1], max(0, self.currentColumn()))
            else:
                self.setCurrentCell(-1, -1)
                self.clearSelection()
            self.setSortingEnabled(True)
            if self.currentItem():
                self.scrollToItem(self.currentItem())

    def highlight(self, row, col, *args):
        d = self.d
        index = self.item(row, 0).source if 0 <= row < self.rowCount() - 1 else None
        d.guides.selected = (d.key, index) if index is not None else None
        d.repaint_views()

    def commit(self, row, col, *, suggested=None):
        """Commit to the source tuple. The edited row may move on refresh."""
        if col == 2:
            return
        d = self.d
        self.notice.stop()
        first, second = (self.item(row, i).text().strip() for i in (0, 1))
        index = self.item(row, 0).source
        pts = d.guides.points(d.key)
        try:
            if index < len(pts):
                old = pts[index]
                if col == 0:
                    point = complex(self.first_coordinate(first), old.imag)
                else:
                    point = complex(old.real, d.units.read(second))
            else:
                if col == 0:
                    self.first_mm = self.first_coordinate(first) if first else None
                    if first.casefold() in ("min", "max"):
                        displayed = self.convert(complex(self.first_mm, 0)).real
                        with QSignalBlocker(self):
                            self.item(row, 0).setText(d.units.show(displayed, True))
                if self.first_mm is None:
                    return
                point = d.guides.endpoint(d.key, self.first_mm)
                if point is not None and not d.guides.locked(d.key, point):
                    self.first_mm = point.real
                    if d.key in (UPPER, LOWER) and d.guides.shared() is not None:
                        d.refresh()
                        return
                    point = None
                if point is None:
                    if not second and suggested is None:
                        return
                    height = d.units.read(second) if suggested is None else suggested
                    point = complex(self.first_mm, height)
            if not d.guides.place(d.key, point, index):
                d.refresh()
        except ValueError:
            d.refresh()
            d.status.setText("Enter a valid coordinate in " + d.units.symbol + ".")

    def replace_text(self, text):
        d = self.d
        try:
            d.guides.import_text(d.key, text, d.units, d.along.isChecked())
        except ValueError as ex:
            d.status.setText(str(ex))

    def text(self, rows, delimiter):
        sources = (self.item(row, 0).source for row in rows)
        return self.d.guides.export_text(
            self.d.key, sources, self.d.units, self.d.along.isChecked(), delimiter
        )

    def paste(self):
        self.replace_text(QApplication.clipboard().text())

    def rows(self):
        return sorted({i.row() for i in self.selectedIndexes()})

    def delete_rows(self):
        d = self.d
        selected = {self.item(row, 0).source for row in self.rows()}
        d.guides.replace(
            d.key, tuple(p for i, p in enumerate(d.guides.points(d.key)) if i not in selected)
        )

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Paste):
            self.paste()
        elif event.matches(QKeySequence.Copy):
            QApplication.clipboard().setText(self.text(self.rows(), "\t"))
        elif event.key() == Qt.Key_Delete:
            self.delete_rows()
        else:
            super().keyPressEvent(event)

    def csv(self, export):
        self.notice.stop()
        self.d.show_hint()
        picker = QFileDialog.getSaveFileName if export else QFileDialog.getOpenFileName
        path, _ = picker(
            self,
            ("Export" if export else "Import") + " measurements",
            "",
            "CSV (*.csv);;All files (*)",
        )
        if not path:
            return
        try:
            if export:
                if not Path(path).suffix:
                    path += ".csv"
                    if Path(path).exists():
                        raise ValueError(
                            "File exists. Select its full name to confirm overwriting."
                        )
                if Path(path).suffix.lower() != ".csv":
                    raise ValueError("Choose a .csv file.")
                order = [self.item(row, 0).source for row in range(self.rowCount() - 1)]
                data = self.d.guides.export_csv(self.d.editor.prefs.units, self.d.key, order)
                write_file(path, data.encode("utf-8"))
                self.d.status.setText(f"Saved measurements to {Path(path).name}")
                self.notice.start()
            else:
                substitution = self.d.guides.import_csv(
                    Path(path).read_text(encoding="utf-8-sig"),
                    self.d.key,
                    self.d.editor.prefs.units,
                )
                message = f"Imported measurements from {Path(path).name}"
                if substitution:
                    requested, selected = substitution
                    message = f"Imported. Requested Slice X = {requested:.12g} mm. Nearest slice X = {selected:.12g} mm."
                self.d.status.setText(message)
                self.notice.start()
        except (OSError, ValueError) as ex:
            if export:
                message = f"Could not save {Path(path).name}.\n\n{ex}"
                if isinstance(ex, OSError):
                    message += "\n\nClose the file in Excel if it is open and check write access."
                QMessageBox.warning(self, "CSV export failed", message, QMessageBox.Ok)
            else:
                self.d.status.setText(str(ex))
