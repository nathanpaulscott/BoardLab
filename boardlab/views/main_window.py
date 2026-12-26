"""Main window and Qt bindings for a single application session."""

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QInputDialog,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from boardlab import __version__
from boardlab.application import BoardLabApplication
from boardlab.controllers.events import Change
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from boardlab.model.longitudinal.registry import METHODS
from boardlab.model.measurements import stringer
from boardlab.units import Units
from boardlab.views import sidebar, toolbar
from boardlab.views.canvas import Canvas
from boardlab.views.dialogs import preferences
from boardlab.views.dialogs.scale import ScaleDialog
from boardlab.views.interpolation import run_fit
from boardlab.views.overlays import CurveOverlays
from boardlab.views.palette import COLORS
from boardlab.views.widgets import STYLE, label


class Editor(QWidget):
    """Compose the Qt views and route user actions to BoardLabApplication."""

    def __init__(self, settings=None, *, initial_board=None):
        """Load preferences, create the initial board and wire the views to this editor."""
        super().__init__()
        self.setWindowTitle(f"BoardLab   /   Surfboard editor  {__version__}")
        self.resize(1400, 900)
        self.setStyleSheet(STYLE)
        self.settings = settings
        method = settings.value("interpolation", "solver", type=str) if settings else "solver"
        if method == "improved":
            method = "original"
        self.app = BoardLabApplication(
            initial_board=initial_board, interpolation=method if method in METHODS else "solver"
        )
        self.prefs = self.app.preferences
        self.ghost = self.app.ghost
        self.editing = self.app.editing
        self.history = self.app.history
        self.selection = self.app.selection
        self._framing = None

        def pref(key, default):
            """Read a setting or use the supplied default when running without settings."""
            return (
                settings.value(key, default, type=type(default))
                if settings is not None
                else default
            )

        self.prefs.show_fins = pref("showFins", True)
        self.prefs.fin_guides = pref("finGuides", True)
        self.prefs.units = Units(pref("unit", 0), pref("denominator", 64))
        self.prefs.along_stringer = pref("alongStringer", True)
        self.prefs.z_factor = pref("zFactor", 1.0)
        self.prefs.line_absolute = pref("lineAbsolute", False)
        self.prefs.line_percent = pref("linePercent", 100.0)
        self.prefs.line_points = pref("linePoints", 1.0)
        self.prefs.follow_bottom = pref("followBottom", False)
        self.styles = json.loads(pref("curveStyles", "{}"))
        self.prefs.default_styles = self.styles
        self.prefs.align = pref("align", True)
        self.absolute = QCheckBox("Absolute scale")
        self.absolute.setChecked(pref("absolute", False))
        self.absolute.setToolTip(
            "Keep one scale across all stations. Clear to fit the selected slice."
        )
        self.overlay = QCheckBox("Overlay all")
        self.overlay.setChecked(pref("overlay", False))
        self.overlay.setToolTip(
            "Show the other slices as faint outlines. Alignment is in Preferences."
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(9, 6, 9, 8)
        toolbar.build(self, outer)
        self.app.interpolation.run = lambda work: run_fit(self, work)
        body = QHBoxLayout()
        outer.addLayout(body, 1)
        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(6)
        body.addWidget(split, 1)
        self.calculated = CurveOverlays(self)
        self.views = {}
        for view in (TOP, SECTION, SIDE):
            self.views[view] = Canvas(self, view)
            split.addWidget(self.views[view])
        split.setSizes([380, 245, 185])
        sidebar.build(self, body)
        outer.addWidget(
            label(
                "Shift + click Top   Scan slice    ·    Arrows   0.1 mm    ·    Ctrl   0.01 mm    ·    Shift   1 mm    ·    Wheel   Zoom    ·    F   Fit    ·    Esc   Exit / Cancel"
            )
        )
        self.app.changes.subscribe(self.on_change)
        self.rebuild()
        self.volume.calculate()

    def on_change(self, change: Change) -> None:
        """React to completed operations without adding entries to undo history."""
        if change in (
            Change.GUIDES,
            Change.GEOMETRY,
            Change.STRUCTURE,
            Change.DOCUMENT,
            Change.DRAG,
        ):
            self.guide_tools.changed(change)
        if change is Change.GUIDES:
            return
        if change is Change.IMAGES:
            self.image_tools.refresh()
        elif change is Change.GHOST:
            self.ghost_tools.refresh()
        elif change is Change.GHOST_SIDE:
            self.views[SIDE].update()
        elif change is Change.STYLE:
            self.rebuild()
        elif change is Change.SELECTION:
            self.sync_selection()
        elif change in (Change.DOCUMENT, Change.STRUCTURE):
            previous = self._framing
            self.rebuild()
            length, x, base = self._framing
            if change is Change.DOCUMENT or previous[0] != length:
                self.fit()
            elif previous[1] != x:
                canvas = self.views[SECTION]
                if not self.absolute.isChecked():
                    canvas.fit()
                elif self.overlay.isChecked() and self.prefs.align:
                    canvas.center += 1j * (base - previous[2])
        else:
            self.calculated.invalidate(dragging=change is Change.DRAG)
            if change is Change.GEOMETRY:
                self.volume.schedule()
            self.refresh()

    def enter_view(self, view):
        """Retire the before-edit overlay when focus moves to another view."""
        if self.before is not None and self.before_view != view:
            self.clear_before()

    def clear_before(self):
        """Drop comparison geometry and schedule a repaint across the three views."""
        self.app.workspace.clear_before()
        for c in self.views.values():
            c.update()

    def scan(self, x):
        """Show a detached section at projected X while retaining the editing viewport."""
        first = self.preview is None
        if not first and self.preview.x == max(0, min(self.board.length, x)):
            return
        old = self.preview
        self.selection.scan(x)
        if old and self.prefs.follow_bottom:
            self.views[SECTION].center += 1j * (
                self.preview.points[BASE].p.imag - old.points[BASE].p.imag
            )
        if first:
            self.clear_before()
            c = self.views[SECTION]
            self.saved_slice_view = c.center, c.span, c.zoom
            c.fit()
            self.pages.setCurrentIndex(1)
            self.scan_exit.show()
            self.undo.setEnabled(False)
            self.redo.setEnabled(False)
            for view in self.views.values():
                view.hits.clear()
        self.pointer.setText(
            f"Scan    X   {self.prefs.units.show(self.display_x(self.preview.x), True)} {self.prefs.units.symbol}"
        )
        p = self.preview.points
        values = (
            self.display_x(self.preview.x),
            2 * p[APEX].p.real,
            (p[DECK].p - p[BASE].p).imag,
            p[BASE].p.imag,
        )
        for field, v in zip(self.measurements, values):
            field.setText(f"{self.prefs.units.show(v, True)} {self.prefs.units.symbol}")
        for c in self.views.values():
            c.update()

    def stop_scan(self):
        """Leave preview mode and restore the previous Slice camera and selection focus."""
        if self.preview is None:
            return
        self.selection.stop_scan()
        c = self.views[SECTION]
        c.center, c.span, c.zoom = self.saved_slice_view
        self.pages.setCurrentIndex(0)
        self.scan_exit.hide()
        self.views[TOP].unsetCursor()
        self.pointer.setText("Move over a view")
        self.refresh()
        self.views[self.key[0]].setFocus()

    def display_x(self, x, view=TOP):
        return self.editing.display_x(x, view)

    def projected_x(self, distance):
        return self.editing.projected_x(distance)

    def update_distances(self):
        """Refresh the rocker index, length readout and station list together."""
        u = self.prefs.units
        self.distance_map = stringer(self.board) if self.prefs.along_stringer else None
        basis = "along stringer" if self.prefs.along_stringer else "projected"
        self.scan_x_title.setText(
            "X along stringer" if self.prefs.along_stringer else "Projected X"
        )
        self.summary.setText(
            f"Board    ·    {u.board_length(self.display_x(self.board.length))} {basis}"
        )
        self.stations.clear()
        self.stations.addItems(
            [
                f"{i + 1}    {self.board.slice_label(i)}      ·      X   {u.show(self.display_x(s.x), True)} {u.symbol}"
                for i, s in enumerate(self.board.slices)
            ]
        )

    def update_units(self):
        """Update measurement labels and controls for the active display preferences."""
        self.update_distances()
        u = self.prefs.units
        self.point_title.setText(
            "CONTROL POINT    /    " + u.symbol + (f"   (1/{u.denominator})" if u.kind == 3 else "")
        )
        self.pointer.setText("Move over a view")

    def save_options(self):
        """Persist application preferences independently of the open board."""
        if self.settings is not None:
            for key, val in dict(
                interpolation=self.prefs.interpolation,
                unit=self.prefs.units.kind,
                alongStringer=self.prefs.along_stringer,
                denominator=self.prefs.units.denominator,
                zFactor=self.prefs.z_factor,
                lineAbsolute=self.prefs.line_absolute,
                linePercent=self.prefs.line_percent,
                linePoints=self.prefs.line_points,
                align=self.prefs.align,
                followBottom=self.prefs.follow_bottom,
                curveStyles=json.dumps(self.prefs.default_styles),
                absolute=self.absolute.isChecked(),
                overlay=self.overlay.isChecked(),
            ).items():
                self.settings.setValue(key, val)
            self.settings.sync()

    def slice_options(self):
        """Save the slice options and refit the section canvas."""
        self.save_options()
        self.views[SECTION].fit()

    def preferences(self):
        previous = self.prefs.units
        preferences.preferences(self)
        if previous != self.prefs.units:
            self.app.guides.units.clear()
        self.guide_tools.changed(Change.STRUCTURE)
        if self.image_tools.dialog:
            self.image_tools.dialog.refresh()

    def color(self, name):
        """Resolve a family colour from the current styles or the palette fallback."""
        return self.styles.get(name, {}).get("color", COLORS.get(name, "#f1dd8a"))

    def curve_style(self, name):
        preferences.curve_style(self, name)

    def copy_profile(self):
        """Detach the current section so subsequent edits cannot change the clipboard."""
        self.editing.copy_profile()
        self.pointer.setText(f"Copied rail profile from slice {self.station + 1}")

    def paste_profile(self):
        """Paste through the model as a single undoable edit outside scan mode."""
        self.run_edit(self.editing.paste_profile)

    def rebuild(self):
        sidebar.rebuild(self)

    def visibility(self, n, view, on):
        self.selection.visibility(n, view, on)

    def deselect(self):
        self.selection.deselect()

    def select(self, key, part="anchor"):
        if self.ghost.selected is not None:
            self.ghost.cancel()
        self.selection.select(tuple(key), part)

    def sync_selection(self):
        for i in range(self.selector.count()):
            if tuple(self.selector.itemData(i)) == self.key:
                self.selector.setCurrentIndex(i)
                break
        self.refresh()

    def inactive_selection(self):
        return self.selection.inactive()

    def selected_geometry(self):
        """Resolve the selection against the current board after any list replacement."""
        return self.board.chain(*self.key)

    def set_tangent_ownership(self, view, name, automatic):
        """Set tangent ownership for the entire curve in the clicked view."""
        self.run_edit(self.editing.auto_tangents, view, name, automatic=automatic)
        self.views[view].setFocus()

    def refresh(self):
        self.selection.reconcile()
        sidebar.refresh(self)

    def focus_field(self, part):
        """Start numeric editing on the first unlocked axis of the requested part."""
        for j in range(2):
            w = self.fields[part, j]
            if w.isEnabled():
                w.setFocus()
                w.selectAll()
                return

    def commit(self, part, j):
        field = self.fields[part, j]
        if not field.isModified() or not field.isEnabled():
            return
        field.setModified(False)
        try:
            self.editing.commit_field(part, j, field.text())
        except ValueError:
            pass
        self.refresh()

    def set_station(self, i):
        self.enter_view(SECTION)
        self.selection.station(i)
        self.views[SECTION].setFocus()

    def escape(self):
        """Cancel the active interaction and dismiss any comparison overlay."""
        if self.guide_tools.escape():
            return
        if self.app.images.active and self.preview is None:
            self.app.images.escape()
            return
        self.cancel()
        self.clear_before()

    def cancel(self):
        """Leave scan mode, clear pending picks and roll a live drag back to its start."""
        self.app.guides.finish(True)
        self.ghost.cancel()
        self.stop_scan()
        for c in self.views.values():
            c.pending = c.drag = c.pan = None
        self.history.cancel_drag()

    def travel(self, redo):
        self.cancel()
        self.history.travel(redo)

    def run_edit(self, operation, *args, **kwargs):
        """Present controller errors without coupling the controller to Qt."""
        try:
            operation(*args, **kwargs)
        except ValueError as exc:
            QMessageBox.warning(self, "Edit", str(exc))

    def toggle(self, n, v, on):
        self.run_edit(self.editing.toggle, n, v, on)
        if self.part is not None:
            self.views[self.key[0]].setFocus()

    def new_family(self):
        """Prompt for a section span and propose its parametric midpoint."""
        names = self.board.names
        index = min(names.index(self.key[1]), len(names) - 2)
        segment, ok = QInputDialog.getItem(
            self,
            "Insert slice point",
            "Split this segment on all slices",
            [a + "  →  " + b for a, b in zip(names, names[1:])],
            index,
            False,
        )
        if not ok:
            return
        self.name_family(segment.split("  →  ")[0], 0.5)

    def name_family(self, after, t):
        """Name and insert a family at parameter t on every corresponding section span."""
        n, ok = QInputDialog.getText(self, "New longitudinal curve", "Name (up to 18 characters)")
        if not ok:
            return
        self.run_edit(self.editing.insert_curve, after, n.strip(), t)

    def new_anchor(self):
        """Request a guide position in the active ruler and convert it to projected X."""
        v, n, i = self.key
        pts, _ = self.board.chain(*self.key)
        j = min(i, len(pts) - 2)
        midpoint = (pts[j].p.real + pts[j + 1].p.real) / 2
        if self.prefs.along_stringer:
            midpoint = self.projected_x(
                (self.display_x(pts[j].p.real) + self.display_x(pts[j + 1].p.real)) / 2
            )
        initial = self.prefs.units.show(self.display_x(midpoint))
        basis = "X along stringer" if self.prefs.along_stringer else "Projected X"
        text, ok = QInputDialog.getText(
            self,
            "Insert guide point",
            f"{basis} ({self.prefs.units.symbol})",
            text=initial,
        )
        if ok:
            try:
                x = midpoint if text == initial else self.projected_x(self.prefs.units.read(text))
            except ValueError:
                QMessageBox.warning(self, "Guide point", "Enter a valid coordinate.")
                return

            self.add_guide_at(v, n, x)

    def add_guide_at(self, v, n, x):
        self.run_edit(self.editing.add_guide_at, v, n, x)
        self.views[v].setFocus()

    def add_slice_at(self, x):
        self.run_edit(self.editing.add_slice_at, x)
        self.views[SECTION].setFocus()

    def remove_slice_at(self, index):
        self.run_edit(self.editing.remove_slice_at, index)
        self.views[self.key[0]].setFocus()

    def remove_anchor(self, key=None):
        """Remove a longitudinal knot or a whole section family according to the view."""
        key = self.key if key is None else key
        if not self.board.can_remove(*key):
            return
        v, n, i = key
        if (
            v == SECTION
            and QMessageBox.question(
                self,
                "Remove slice point",
                f"Remove {n} from all {len(self.board.slices)} slices and delete its Top and Side guides?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return

        self.run_edit(self.editing.remove_anchor, key)
        self.views[v].setFocus()

    def scale_dialog(self):
        """Finish any scan before comparing the two independent sizes."""
        self.cancel()
        dialog = ScaleDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def fit(self):
        """Reframe all three canvases around the current board."""
        for c in self.views.values():
            c.fit()

    def reset(self):
        """Start an untitled example board and record the previous geometry for undo."""
        self.stop_scan()
        self.app.reset()
        self.setWindowTitle(f"BoardLab   /   Surfboard editor  {__version__}")
        self.fit()

    def closeEvent(self, event):
        """Honour the file controller's unsaved-change decision on window close."""
        if self.settings is not None and not self.files.confirm():
            event.ignore()
        else:
            self.guide_tools.close()
            event.accept()

    @property
    def board(self):
        return self.app.document.board

    @board.setter
    def board(self, value):
        self.app.document.board = value

    @property
    def styles(self):
        return self.app.document.styles

    @styles.setter
    def styles(self, value):
        self.app.document.styles = value

    @property
    def profile(self):
        return self.app.workspace.profile

    @property
    def before(self):
        return self.app.workspace.before

    @property
    def before_view(self):
        return self.app.workspace.before_view

    @property
    def preview(self):
        return self.app.workspace.preview

    @property
    def hidden(self):
        return self.app.workspace.hidden

    @hidden.setter
    def hidden(self, value):
        self.app.workspace.hidden = value

    @property
    def scale_preview(self):
        return self.app.workspace.scale_preview

    @property
    def part(self):
        return self.app.workspace.selection.part

    @property
    def station(self):
        return self.app.workspace.selection.station

    @property
    def key(self):
        return self.app.workspace.selection.key

    @property
    def past(self):
        return self.app.history.past

    @property
    def future(self):
        return self.app.history.future
