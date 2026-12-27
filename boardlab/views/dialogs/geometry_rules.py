"""Read-only reference generated from the geometry model's editing rules."""

from html import escape

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

from boardlab.model.rules import MODE_DESCRIPTIONS, POINT_RULES
from boardlab.views.palette import MINT


def _reference():
    """Use the same order and wording as the model, including any added modes."""
    rows = []
    for i, rule in enumerate(POINT_RULES):
        shade = "#192f40" if i % 2 else "#142534"
        rows.append(
            f'<tr bgcolor="{shade}"><td><b>{escape(rule.label)}</b></td>'
            f"<td>{escape(', '.join(rule.modes))}</td>"
            f"<td>{escape(rule.anchor)}</td>"
            f"<td>{escape(rule.handles)}</td></tr>"
        )
    modes = "".join(
        f'<tr><td width="20%"><b>{escape(mode)}</b></td><td>{escape(description)}</td></tr>'
        for mode, description in MODE_DESCRIPTIONS.items()
    )
    return f"""
        <table width="100%" cellspacing="0" cellpadding="8">
            <tr bgcolor="#20394c">
                <th width="20%" align="left">Point</th>
                <th width="22%" align="left">Tangent types</th>
                <th width="26%" align="left">Anchor</th>
                <th width="32%" align="left">Handles</th>
            </tr>
            {"".join(rows)}
        </table>
        <h3 style="color:{MINT}">Tangent types</h3>
        <table width="100%" cellspacing="0" cellpadding="6">{modes}</table>
    """


class GeometryRules(QDialog):
    """A scrollable, selectable reference that leaves Preferences open."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Geometry Rules")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(QSize(832, 650).boundedTo(self.screen().availableSize() * 0.92))
        layout = QVBoxLayout(self)
        reference = QTextBrowser()
        reference.setAccessibleName("Point constraints and tangent types")
        reference.setFrameShape(QTextBrowser.NoFrame)
        reference.setHtml(_reference())
        layout.addWidget(reference)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
