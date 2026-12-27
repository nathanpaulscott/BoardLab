"""Qt presentation functions for the BoardLab editor."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from boardlab.model.entities import BASE, DECK, SECTION, SIDE, TOP
from boardlab.model.measurements import stringer
from boardlab.views.palette import AXES, INK, MINT, PARTS
from boardlab.views.widgets import button, label


def build(window, body):
    right = QVBoxLayout()
    body.addLayout(right)
    scroll = QScrollArea()
    scroll.setFixedWidth(342)
    scroll.setWidgetResizable(True)
    right.addWidget(scroll, 1)
    panel = QWidget()
    window.pages = QStackedWidget()
    window.pages.addWidget(panel)
    scroll.setWidget(window.pages)
    scan_panel = QWidget()
    window.pages.addWidget(scan_panel)
    info = QVBoxLayout(scan_panel)
    info.addWidget(label("CONTINUOUS SLICE    /    READ ONLY", "heading"))
    window.measurements = []
    for title in (
        "Projected X",
        "Apex width",
        "Stringer thickness",
        "Bottom rocker",
    ):
        info.addSpacing(12)
        heading = label(title)
        if not window.measurements:
            window.scan_x_title = heading
        info.addWidget(heading)
        number = label("", "brand")
        info.addWidget(number)
        window.measurements.append(number)
    info.addSpacing(15)
    hint = label("Move across Top to scan. Click again or press Esc to return to editing.")
    hint.setWordWrap(True)
    info.addWidget(hint)
    info.addStretch()
    col = QVBoxLayout(panel)
    col.setSpacing(7)
    col.addWidget(label("DESIGN SLICE", "heading"))
    window.stations = QComboBox()
    window.stations.activated.connect(window.set_station)
    col.addWidget(window.stations)
    row = QHBoxLayout()
    for box in (window.absolute, window.overlay):
        row.addWidget(box)
        box.toggled.connect(window.slice_options)
    col.addLayout(row)
    col.addSpacing(5)
    col.addWidget(label("LONGITUDINAL CURVES", "heading"))
    window.matrix = QGridLayout()
    window.matrix.setHorizontalSpacing(1)
    col.addLayout(window.matrix)
    legend = label("○  Editable anchor       ●  Locked anchor")
    legend.setStyleSheet("color:#93aec1;font-size:12px")
    col.addWidget(legend)
    window.add_family = button("+  Insert slice point and curve", window.new_family)
    col.addWidget(window.add_family)
    col.addSpacing(6)
    window.point_title = label("", "heading")
    col.addWidget(window.point_title)
    window.selector = QComboBox()
    window.selector.setPlaceholderText("Select a control point")
    window.selector.activated.connect(lambda i: window.select(window.selector.itemData(i)))
    col.addWidget(window.selector)
    window.status = label("")
    window.status.setStyleSheet("color:" + MINT)
    col.addWidget(window.status)
    grid = QGridLayout()
    col.addLayout(grid)
    window.axes = [label(""), label("")]
    for j, w in enumerate(window.axes):
        grid.addWidget(w, 0, j + 1, Qt.AlignCenter)
    window.fields = {}
    for i, part in enumerate(PARTS):
        w = label(part.title())
        w.setStyleSheet("color:" + INK[i])
        grid.addWidget(w, i + 1, 0)
        for j in range(2):
            f = QLineEdit()
            f.setAlignment(Qt.AlignRight)
            f.setMinimumWidth(70)
            f.editingFinished.connect(lambda p=part, c=j: window.commit(p, c))
            grid.addWidget(f, i + 1, j + 1)
            window.fields[part, j] = f
    col.addWidget(label("TANGENT TYPE", "heading"))
    window.mode = QComboBox()
    window.mode.textActivated.connect(lambda m: window.run_edit(window.editing.set_tangent_mode, m))
    col.addWidget(window.mode)
    row = QHBoxLayout()
    window.add = button("+ Guide point", window.new_anchor)
    window.delete = button("Remove point", window.remove_anchor)
    row.addWidget(window.add)
    row.addWidget(window.delete)
    col.addLayout(row)
    col.addSpacing(5)
    col.addWidget(label("CALCULATED CURVES   /   READ ONLY", "heading"))
    col.addWidget(window.calculated)
    col.addStretch()
    right.addWidget(label("POINTER", "heading"))
    window.pointer = label("Move over a view")
    # Let long readings grow vertically without taking width from the canvases.
    window.pointer.setFixedWidth(scroll.width())
    window.pointer.setWordWrap(True)
    window.pointer.setStyleSheet("color:#7ee6d7;padding:5px;background:#0e1d2a")
    right.addWidget(window.pointer)


def rebuild(window):
    """Recreate the family controls and selector from current document topology."""
    window.calculated.invalidate()
    window.volume.schedule()
    window.update_units()
    b = window.board
    while window.matrix.count():
        w = window.matrix.takeAt(0).widget()
        w.hide()
        w.deleteLater()
    window.matrix.addWidget(label("Curve"), 0, 0, 2, 1, Qt.AlignCenter)
    for start, title in ((1, "Show"), (3, "Edit"), (5, "Auto-fit")):
        heading = label(title)
        heading.setAlignment(Qt.AlignCenter)
        heading.setStyleSheet("color:#63e7d1;font-weight:600;border-bottom:1px solid #486477")
        window.matrix.addWidget(heading, 0, start, 1, 2)
        for j, view in enumerate((TOP, SIDE), start):
            window.matrix.setColumnMinimumWidth(j, 30)
            window.matrix.addWidget(label(view), 1, j, Qt.AlignCenter)
    window.auto_fit = {}
    window.selector.clear()
    for i, n in enumerate(b.names, 2):
        w = button(n, lambda name=n: window.curve_style(name))
        w.setStyleSheet("color:" + window.color(n))
        w.setToolTip("Edit longitudinal colour and width")
        window.matrix.addWidget(w, i, 0)
        window.selector.addItem(f"Slice    /    {n}", (SECTION, n, window.station))
        for j, v in enumerate((TOP, SIDE) * 3, 1):
            if j > 4 and not b.can_toggle(n, v):
                continue
            cb = QCheckBox()
            action = ("Show", "Edit", "Auto-fit")[(j - 1) // 2]
            cb.setAccessibleName(f"{action} {n} in {v}")
            if j <= 2:
                available = v != TOP or n not in (DECK, BASE)
                cb.setEnabled(available)
                cb.setChecked(available and (v, n) not in window.hidden)
                cb.setToolTip(
                    f"Show {n} in {v} without changing edit permissions"
                    if available
                    else "Stringers have a Side projection only"
                )
                cb.clicked.connect(lambda on, name=n, view=v: window.visibility(name, view, on))
            elif j <= 4:
                cb.setChecked(v in b.longitudinal[n].editable)
                cb.setEnabled(b.can_toggle(n, v))
                if cb.isEnabled():
                    cb.setToolTip(
                        f"Checked means this view controls {AXES[v][1]} in every slice. "
                        "Untick for slice control."
                    )
                cb.clicked.connect(lambda on, name=n, view=v: window.toggle(name, view, on))
            else:
                window.auto_fit[n, v] = cb
                cb.setToolTip(
                    "Fit all tangents automatically. Clear to keep the current handles. "
                    "Turn off Edit to change this setting."
                )
                cb.clicked.connect(
                    lambda on, name=n, view=v: window.set_tangent_ownership(view, name, on)
                )
            window.matrix.addWidget(cb, i, j, Qt.AlignCenter)
    for v in (TOP, SIDE):
        for n in b.names:
            for i, _ in enumerate(b.longitudinal[n].active(v) or []):
                window.selector.addItem(f"{v}    /    {n}    /    {i + 1}", (v, n, i))
    window.sync_selection()


def refresh(window):
    """Update fields, permissions and canvases for the current selection.

    Use this after ordinary coordinate changes. If an operation changes which
    points can be selected, rebuild the selector first.
    """
    # A manual handle edit can change ownership without rebuilding the matrix.
    for (name, view), box in window.auto_fit.items():
        projection = window.board.projection(name, view)
        box.setChecked(projection.tangent_auto)
        box.setEnabled(not projection.editable)
    active = window.board.slices[window.station]
    window._framing = (window.board.length, active.x, active.points[BASE].p.imag)
    if window.prefs.along_stringer and window.distance_map is not stringer(window.board):
        window.update_distances()
    v, n, k = window.key
    window.stations.setCurrentIndex(window.station)
    window.undo.setEnabled(bool(window.past))
    window.redo.setEnabled(bool(window.future))
    for canvas in window.views.values():
        canvas.update()
    inactive = window.inactive_selection()
    window.selector.setPlaceholderText(
        f"{v}   /   {n}   /   {k + 1}   (locked)" if inactive else "Select a control point"
    )
    if inactive:
        window.selector.setCurrentIndex(-1)
    if window.part is None:
        window.selector.setCurrentIndex(-1)
        window.status.setText("No point selected")
        window.mode.setEnabled(False)
        window.mode.setCurrentIndex(-1)
        window.add.setEnabled(False)
        window.delete.setEnabled(False)
        for f in window.fields.values():
            f.setEnabled(False)
            f.clear()
        return
    pts, i = window.selected_geometry()
    a = pts[i]
    policy = window.editing.point_rules()
    choices = policy.rule.modes
    if tuple(window.mode.itemText(j) for j in range(window.mode.count())) != choices:
        window.mode.clear()
        window.mode.addItems(choices)
    for j, mode in enumerate(choices):
        window.mode.model().item(j).setEnabled(policy.reason(mode) is None)
    window.mode.setEnabled(len(policy.modes) > 1)
    window.mode.setToolTip(policy.hint)
    window.mode.setCurrentText(policy.mode)
    if not policy.editable:
        detail = "Guide locked"
    elif policy.mode == "Passive":
        detail = "Passive · drag along curve" if policy.can_slide else "Passive · position locked"
    elif window.part != "anchor" and policy.mode == "Fixed angle":
        detail = policy.mode
    else:
        locks = policy.locks(window.part)
        free = " + ".join(axis for axis, locked in zip(AXES[v], locks) if not locked)
        detail = free + " free" if free else "Position locked"
    window.status.setText(f"{window.part.title()}    ·    {detail}")
    for j, w in enumerate(window.axes):
        w.setText(AXES[v][j])
    for (part, j), f in window.fields.items():
        p = a.at(part)
        f.setEnabled(not policy.locks(part)[j])
        f.setText(
            "—"
            if p is None
            else window.prefs.units.show(p.imag if j else window.display_x(p.real, v))
        )
    window.add.setEnabled(v != SECTION and not inactive)
    window.delete.setEnabled(window.board.can_remove(*window.key))
