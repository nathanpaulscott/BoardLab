"""Qt menus, file pickers, confirmation and QSaveFile adapter.

DocumentController owns paths, saved signatures and the load/save sequence.
"""

from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
)

from boardlab.model.entities import SECTION
from boardlab.model.import_checks import geometry_warnings


def write_file(path, data):
    """Commit the complete byte stream through QSaveFile or raise OSError."""
    f = QSaveFile(str(path))
    if not f.open(QIODevice.WriteOnly) or f.write(data) != len(data) or not f.commit():
        raise OSError(f.errorString())


def options(parent):
    """Return FreeCAD export mode and sampling counts, or None on cancellation."""
    d = QDialog(parent)
    d.setWindowTitle("Export FreeCAD document")
    form = QFormLayout(d)
    mode = QComboBox()
    mode.addItems(
        [
            "Solid with design curves and slices",
            "Solid with dense curves and slices",
            "Open skin mesh",
        ]
    )
    form.addRow("Geometry", mode)
    fields = []
    for title, low, high, default in (
        ("Longitudinal lines per half", 3, 250, 20),
        ("Slices including ends", 2, 500, 50),
        ("Mesh stations", 3, 600, 161),
        ("Intervals per Bézier span", 1, 64, 12),
    ):
        field = QSpinBox()
        field.setRange(low, high)
        field.setValue(default)
        fields.append(field)
        form.addRow(title, field)
    note = QLabel()
    form.addRow(note)

    def update(i):
        """Show only the sampling fields used by the selected export mode."""
        for j, f in enumerate(fields):
            form.setRowVisible(f, i == 1 + j // 2)
        note.setText(
            [
                "Recommended for rendering. Hide either curve group in FreeCAD.",
                "Lines follow design guides with arc-length spacing between them.",
                "Triangular mesh with open nose and tail.",
            ][i]
        )
        d.adjustSize()

    mode.currentIndexChanged.connect(update)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(d.accept)
    buttons.rejected.connect(d.reject)
    form.addRow(buttons)
    update(0)
    if d.exec():
        return (mode.currentIndex(), *(f.value() for f in fields))


class Files:
    """Manage file actions and the last saved document state for one editor.

    A native save establishes a path and a clean state. Export produces a separate
    copy. Imported and recovered files start without a native save path.
    """

    def __init__(self, e, bar):
        """Connect the editor's file actions and capture the initial document state."""
        self.e = e
        self.documents = e.app.documents
        self.saved = self.state()
        button = QPushButton("File")
        menu = QMenu(button)
        menu.setStyleSheet(
            "QMenu::item { padding: 7px 25px } QMenu::item:selected { background: #315972 }"
        )
        button.setMenu(menu)
        bar.addWidget(button)
        for title, shortcut, fn in [
            ("Open board…", "Ctrl+O", self.open),
            ("Save S3DX", "Ctrl+S", self.save),
            ("Save S3DX as…", "Ctrl+Shift+S", lambda: self.save(True)),
            ("Import standard geometry only…", "Ctrl+I", lambda: self.open(True)),
            ("Export plain Shape3D copy…", "Ctrl+E", lambda: self.export(False)),
            ("Export FreeCAD…", "", lambda: self.export(True)),
        ]:
            if shortcut == "Ctrl+I":
                menu.addSeparator()
            a = menu.addAction(title)
            a.triggered.connect(lambda checked=False, call=fn: self.run(call))
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
                e.addAction(a)

    def run(self, fn):
        """Cancel any ongoing gesture and report file operation failures in the UI."""
        self.e.cancel()
        try:
            return fn()
        except Exception as ex:
            QMessageBox.warning(self.e, "File operation failed", str(ex) or type(ex).__name__)
            return False

    def state(self):
        """Use the same native model and style data as Save for dirty checks."""
        return self.documents.signature()

    @property
    def path(self):
        return self.documents.state.path

    @path.setter
    def path(self, value):
        self.documents.state.path = value

    @property
    def saved(self):
        return self.documents.state.saved

    @saved.setter
    def saved(self, value):
        self.documents.state.saved = value

    def confirm(self):
        """Return whether the pending action may discard the current document."""
        if self.state() == self.saved:
            return True
        choice = QMessageBox.question(
            self.e,
            "BoardLab",
            "Save changes to an S3DX file?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
        )
        return choice == QMessageBox.Discard or (choice == QMessageBox.Save and self.run(self.save))

    def open(self, shape=False):
        """Read a candidate before replacing the document and resetting history.

        With shape enabled, import only standard geometry. Reuse a path for saving only
        when the native snapshot loaded successfully.
        """
        filename, _ = QFileDialog.getOpenFileName(
            self.e,
            "Import Shape3D" if shape else "Open board",
            "",
            "Shape3D (*.s3dx *.S3DX)" if shape else "Boards (*.s3dx *.S3DX)",
        )
        if not filename:
            return
        p = Path(filename)
        old = self.e.board
        warning = self.documents.open(p, shape, self.confirm)
        if old is self.e.board:
            return
        findings = geometry_warnings(self.e.board)
        if findings:
            lines = findings[:10]
            if len(findings) > len(lines):
                lines.append(f"Plus {len(findings) - len(lines)} more findings.")
            message = "These features may be intentional. No repairs were made.\n\n"
            if warning:
                message = f"BoardLab snapshot skipped. {warning}\n\n" + message
            QMessageBox.warning(self.e, "Check imported geometry", message + "\n".join(lines))
        elif warning:
            QMessageBox.warning(self.e, "BoardLab snapshot skipped", warning)
        self.e.views[SECTION].setFocus()

    def destination(self, ext, plain=False):
        """Ask for an output path and return None when the dialog is cancelled."""
        dialog = QFileDialog(self.e, "Save file")
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setDefaultSuffix(ext)
        dialog.setNameFilter(f"{ext} (*.{ext})")
        dialog.selectFile(self.documents.state.stem + ("_plain" if plain else "") + "." + ext)
        if dialog.exec():
            return Path(dialog.selectedFiles()[0])

    def save(self, as_new=False):
        """Save verified native S3DX and update the clean state only after commit."""
        p = self.destination("s3dx") if as_new or not self.path else self.path
        if not p:
            return False
        self.documents.save_as(p, write_file)
        self.e.pointer.setText("Saved " + p.name)
        return True

    def export(self, cad):
        """Write a FreeCAD or plain Shape3D copy without changing the native path."""
        if cad:
            args = options(self.e)
            if args is None:
                return
        p = self.destination("FCStd" if cad else "s3dx", plain=not cad)
        if not p:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.documents.export(p, args if cad else None, write_file)
        finally:
            QApplication.restoreOverrideCursor()
        self.e.pointer.setText("Exported " + p.name)
