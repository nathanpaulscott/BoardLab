"""Coordinate editors for the measurement table's final, unsorted entry row."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QStyledItemDelegate


class GuideEntry(QStyledItemDelegate):
    """Offer the current curve's ordinate without committing a draft measurement."""

    def __init__(self, table):
        super().__init__(table)
        self.table = table

    def setEditorData(self, editor, index):
        super().setEditorData(editor, index)
        editor.suggestion = None
        if index.column() == 1 and index.row() == self.table.rowCount() - 1 and not editor.text():
            suggestion = self.table.suggestion()
            if suggestion is not None:
                editor.suggestion = suggestion
                editor.setText(self.table.d.units.show(suggestion, True))
                editor.selectAll()

    def setModelData(self, editor, model, index):
        # Never round-trip the formatted text of an accepted suggestion.
        if editor.suggestion is not None and not editor.isModified():
            self.table.commit(index.row(), 1, suggested=editor.suggestion)
        else:
            super().setModelData(editor, model, index)

    def eventFilter(self, editor, event):
        table = self.table
        if event.type() == QEvent.KeyPress and event.matches(QKeySequence.Paste):
            text = QApplication.clipboard().text()
            if any(separator in text for separator in ("\t", "\n", ",", ";")):
                self.closeEditor.emit(editor, self.EndEditHint.RevertModelCache)
                table.replace_text(text)
                return True
        if (
            event.type() == QEvent.KeyPress
            and event.key() in (Qt.Key_Tab, Qt.Key_Return, Qt.Key_Enter)
            and table.currentRow() == table.rowCount() - 1
        ):
            # Skip the read-only Error column. A new measurement may have
            # moved anywhere in the sorted table during commitData.
            count, col = table.rowCount(), table.currentColumn()
            self.commitData.emit(editor)
            self.closeEditor.emit(editor)
            if table.rowCount() > count:
                table.append_row()
            elif col == 0 and table.first_mm is not None:
                table.setCurrentCell(count - 1, 1)
                table.editItem(table.currentItem())
            return True
        return super().eventFilter(editor, event)
