"""Qt presentation functions for the BoardLab editor."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
)

from boardlab.model.entities import SECTION, SIDE
from boardlab.model.longitudinal.registry import METHODS
from boardlab.units import DENOMINATORS, NAMES, Units
from boardlab.views.dialogs.geometry_rules import GeometryRules
from boardlab.views.palette import COLORS
from boardlab.views.widgets import button, label


def preferences(window):
    """Edit view and measurement preferences with a reversible line-width preview."""
    window.stop_scan()
    d = QDialog(window)
    d.setWindowTitle("Preferences")
    form = QFormLayout(d)
    form.setSpacing(14)
    form.setVerticalSpacing(8)
    units = QComboBox()
    units.addItems(NAMES)
    units.setCurrentIndex(window.prefs.units.kind)
    precision = QComboBox()
    precision.addItems([f"1/{n} in" for n in DENOMINATORS])
    precision.setCurrentIndex(DENOMINATORS.index(window.prefs.units.denominator))
    precision.setEnabled(window.prefs.units.kind == 3)
    units.currentIndexChanged.connect(lambda i: precision.setEnabled(i == 3))
    factor = QDoubleSpinBox()
    factor.setRange(1, 10)
    factor.setDecimals(2)
    factor.setSingleStep(0.25)
    factor.setValue(window.prefs.z_factor)
    factor.setSuffix(" ×")
    factor.setMinimumHeight(30)
    overlay = QCheckBox("Overlay all slices")
    overlay.setChecked(window.overlay.isChecked())
    align = QComboBox()
    align.setEnabled(overlay.isChecked())
    overlay.toggled.connect(align.setEnabled)
    align.addItems(["Match bottom stringers", "Actual Z heights"])
    align.setCurrentIndex(int(not window.prefs.align))
    form.addRow("Display units", units)
    form.addRow("Fraction precision", precision)
    basis = QComboBox()
    basis.setObjectName("xMeasurement")
    basis.addItems(["Along a straight line", "Along the bottom stringer"])
    basis.setCurrentIndex(int(window.prefs.along_stringer))
    basis.setToolTip("Measure X from the tail. This does not change the drawn shape.")
    form.addRow("X measurements", basis)
    form.addRow("Side Z exaggeration", factor)
    form.addRow("", label("1.00 × is true scale"))
    form.addRow("Slice view", overlay)
    form.addRow("Overlay alignment", align)
    follow = QCheckBox("Hold bottom stringer fixed and move Z scale")
    follow.setChecked(window.prefs.follow_bottom)
    form.addRow("Continuous slice", follow)
    saved_outline = QCheckBox("Show saved outline")
    saved_outline.setObjectName("showSavedOutline")
    saved_outline.setChecked(window.prefs.show_saved_outline)
    saved_outline.setToolTip("Compare Top, Side and Slice with the board as opened or last saved.")
    form.addRow("All views", saved_outline)
    reset_widths = QCheckBox("Clear all local line widths on OK")
    previous = window.prefs.line_absolute, window.prefs.line_percent, window.prefs.line_points
    mode = QComboBox()
    mode.addItems(["Scale", "Absolute"])
    mode.setCurrentIndex(int(window.prefs.line_absolute))
    widths = QStackedWidget()
    scale, points = QDoubleSpinBox(), QDoubleSpinBox()
    scale.setObjectName("linePercent")
    points.setObjectName("linePoints")
    for field, low, high, step, decimals, suffix, value in (
        (scale, 10, 500, 10, 0, " %", window.prefs.line_percent),
        (points, 0.1, 6, 0.25, 2, " pt", window.prefs.line_points),
    ):
        field.setDecimals(decimals)
        field.setRange(low, high)
        field.setSingleStep(step)
        field.setSuffix(suffix)
        field.setValue(value)
        field.setMinimumHeight(30)
        widths.addWidget(field)
    widths.setCurrentIndex(mode.currentIndex())
    row = QHBoxLayout()
    row.addWidget(mode)
    row.addWidget(widths)
    form.addRow("Global line width", row)
    form.addRow("", label("Curves and tangents in all views"))

    form.addRow("", reset_widths)
    choices = QVBoxLayout()
    choices.setSpacing(3)
    methods = {}
    for key, (title, _) in METHODS.items():
        option = QRadioButton(title)
        option.setObjectName("interpolation_" + key)
        option.setChecked(window.prefs.interpolation == key)
        choices.addWidget(option)
        methods[key] = option
    form.addRow("Tangent interpolation", choices)
    explanation = "Applies to Top and Side curves with Auto-fit on and Edit off."
    summary = window.app.interpolation.summary
    info = label(explanation + ("\n\n" + summary if summary else ""))
    info.setWordWrap(True)
    form.addRow("", info)

    def preview_lines():
        """Apply temporary stroke settings to all canvases while the dialog is open."""
        widths.setCurrentIndex(mode.currentIndex())
        window.prefs.line_absolute = bool(mode.currentIndex())
        window.prefs.line_percent = scale.value()
        window.prefs.line_points = points.value()
        for view in window.views.values():
            view.update()

    mode.currentIndexChanged.connect(preview_lines)
    scale.valueChanged.connect(preview_lines)
    points.valueChanged.connect(preview_lines)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    rules = buttons.addButton("Geometry Rules", QDialogButtonBox.HelpRole)
    rules.setObjectName("geometryRules")
    rules.setToolTip("View the editing rules for anchors and tangent handles.")
    buttons.helpRequested.connect(lambda: GeometryRules(d).open())
    recalculate = buttons.addButton("Recalculate", QDialogButtonBox.ActionRole)
    recalculate.setToolTip(
        "Apply preferences and refit non-editable curves with automatic tangents"
    )
    recalculate.clicked.connect(lambda: d.done(2))
    buttons.accepted.connect(d.accept)
    buttons.rejected.connect(d.reject)
    form.addRow(buttons)
    result = d.exec()
    if result:
        method = next(key for key, option in methods.items() if option.isChecked())
        if result == 2 or method != window.prefs.interpolation:
            window.app.interpolation.select(method)
        window.prefs.along_stringer = bool(basis.currentIndex())
        window.prefs.follow_bottom = follow.isChecked()
        window.prefs.show_saved_outline = saved_outline.isChecked()
        if reset_widths.isChecked():
            window.app.documents.clear_line_widths()
        window.prefs.units = Units(units.currentIndex(), DENOMINATORS[precision.currentIndex()])
        if window.prefs.z_factor != factor.value():
            window.prefs.z_factor = factor.value()
            window.views[SIDE].fit()
        window.overlay.setChecked(overlay.isChecked())
        if window.prefs.align != (align.currentIndex() == 0):
            window.prefs.align = align.currentIndex() == 0
            if window.overlay.isChecked():
                window.views[SECTION].fit()
        window.save_options()
        window.update_units()
        window.refresh()
    else:
        window.prefs.line_absolute, window.prefs.line_percent, window.prefs.line_points = previous
        for view in window.views.values():
            view.update()
    d.deleteLater()


def curve_style(window, name):
    """Edit display overrides for one family's longitudinal curves."""
    d = QDialog(window)
    d.setWindowTitle(name + " · Longitudinal curves")
    form = QFormLayout(d)
    local = window.styles.get(name, {}).copy()
    width = QDoubleSpinBox()
    width.setRange(0, 6)
    width.setSingleStep(0.25)
    width.setSuffix(" pt")
    width.setSpecialValueText("Use global width")
    width.setValue(local.get("width", 0))

    def paint():
        val = local.get("color", COLORS.get(name, "#f1dd8a"))
        pick.setText(val)
        pick.setStyleSheet("color:" + val)

    def choose():
        c = QColorDialog.getColor(QColor(pick.text()), d)
        if c.isValid():
            local["color"] = c.name()
            paint()

    def reset():
        local.clear()
        width.setValue(0)
        paint()

    pick = button("", choose)
    paint()
    form.addRow("Colour", pick)
    form.addRow("Width", width)
    form.addRow(button("Reset to defaults", reset))
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.accepted.connect(d.accept)
    box.rejected.connect(d.reject)
    form.addRow(box)
    if d.exec():
        local.pop("width", None)
        if width.value():
            local["width"] = width.value()
        window.app.documents.set_curve_style(name, local)
        window.save_options()
    d.deleteLater()
