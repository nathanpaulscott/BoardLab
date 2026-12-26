"""Qt presentation functions for the BoardLab editor."""

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
)

from boardlab.views.dialogs import fins as fin_ui
from boardlab.views.dialogs.ghost import GhostTools
from boardlab.views.dialogs.guides import GuideTools
from boardlab.views.dialogs.images import ImageTools
from boardlab.views.dialogs.volume import VolumeButton
from boardlab.views.file_menu import Files
from boardlab.views.widgets import button, label


def build(window, outer):
    bar = QHBoxLayout()
    outer.addLayout(bar)
    bar.addWidget(label("BoardLab", "brand"))
    bar.addSpacing(16)
    window.files = Files(window, bar)
    window.summary = label("")
    bar.addWidget(window.summary)
    window.volume = VolumeButton(window)
    bar.addWidget(window.volume)
    bar.addStretch()
    window.guide_tools = GuideTools(window)
    window.image_tools = ImageTools(window)
    window.ghost_tools = GhostTools(window)
    window.undo = button("Undo", lambda: window.travel(False))
    window.redo = button("Redo", lambda: window.travel(True))
    window.scan_exit = button("Exit scan   Esc", window.stop_scan)
    window.scan_exit.hide()
    bar.addWidget(window.scan_exit)
    for w in (
        window.ghost_tools.button,
        window.image_tools.button,
        window.guide_tools.button,
        button("Scale…", window.scale_dialog),
        button("Fin boxes…", lambda: fin_ui.manage(window)),
        button("Preferences…", window.preferences),
        window.undo,
        window.redo,
        button("Fit all", window.fit),
        button("Reset", window.reset),
    ):
        bar.addWidget(w)
    for seq, fn in [
        ("Ctrl+,", window.preferences),
        ("Ctrl+Z", lambda: window.guide_tools.undo(False)),
        ("Ctrl+Shift+Z", lambda: window.guide_tools.undo(True)),
        ("Ctrl+Y", lambda: window.guide_tools.undo(True)),
        ("Esc", window.escape),
        ("F", window.fit),
    ]:
        QShortcut(QKeySequence(seq), window, activated=fn)
