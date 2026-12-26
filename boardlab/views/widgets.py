"""Common Qt widget factories and desktop palette."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

STYLE = """
QWidget {background:#142534;color:#deebf3;font-size:13px}
QLabel#heading {color:#83acbf;font-weight:600;font-size:11px;letter-spacing:1px}
QLabel#brand {font-weight:700;font-size:18px;color:#63e7d1}
QPushButton,QLineEdit,QComboBox {background:#20394c;border:1px solid #315066;border-radius:4px;padding:4px 7px;min-height:17px}
QPushButton:hover,QLineEdit:focus,QComboBox:focus {border-color:#5ee5cf}
QPushButton:disabled,QLineEdit:disabled {background:#172b3b;color:#8299ab;border-color:#253e50}
QCheckBox::indicator {width:14px;height:14px;border-radius:3px;border:1px solid #486477;background:#172b3b}
QCheckBox::indicator:checked {background:#57d6c0;border-color:#57d6c0}
QCheckBox::indicator:checked:disabled {background:#547986}
QCheckBox::indicator:unchecked:disabled {background:#142534;border-color:#243a4b}
QSplitter::handle {background:#0a1520}
QScrollArea {border:none}
"""


def label(text, style=""):
    """Create a label with an optional local stylesheet."""
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(style)
    return w


def button(text, fn):
    """Connect a push button to the supplied action."""
    w = QPushButton(text)
    w.clicked.connect(lambda: fn())
    return w
