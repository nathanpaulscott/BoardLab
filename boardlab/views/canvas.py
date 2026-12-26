"""Thin QWidget boundary. Screen gestures stay local to each projection."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from boardlab.views import camera, context_menu, interaction, picking, rendering


class Canvas(QWidget):
    """Store the viewport, screen hits and the active pointer gesture."""

    def __init__(self, editor, view):
        """Bind this view to the shared editor and initialise its camera and gestures."""
        super().__init__()
        self.e = editor
        self.view = view
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setMinimumSize(320, 130)
        self.pending = None
        self.drag = self.pan = None
        self.hits = []
        self.ghost_paths = []
        self.fit()

    def offset(self, index):
        return camera.offset(self, index)

    def fit(self):
        return camera.fit(self)

    def scales(self):
        return camera.scales(self)

    def screen(self, p):
        return camera.screen(self, p)

    def world(self, p):
        return camera.world(self, p)

    def line_width(self, default):
        return rendering.line_width(self, default)

    def paintEvent(self, event):
        return rendering.paint(self)

    def ghost_hit(self, pos):
        return picking.ghost_hit(self, pos)

    def nearby(self, pos):
        return picking.nearby(self, pos)

    def hit(self, pos):
        return picking.hit(self, pos)

    def insertion_actions(self, menu, pos):
        return context_menu.insertion_actions(self, menu, pos)

    def tangent_actions(self, menu, pos, hits):
        return context_menu.tangent_actions(self, menu, pos, hits)

    def choose_point(self, pos, hits, numeric):
        return context_menu.choose_point(self, pos, hits, numeric)

    def pick(self, key, part, numeric):
        return context_menu.pick(self, key, part, numeric)

    def keyPressEvent(self, event):
        return interaction.keyPressEvent(self, event)

    def wheelEvent(self, event):
        return camera.wheelEvent(self, event)

    def mousePressEvent(self, event):
        return interaction.mousePressEvent(self, event)

    def mouseMoveEvent(self, event):
        return interaction.mouseMoveEvent(self, event)

    def mouseReleaseEvent(self, event):
        return interaction.mouseReleaseEvent(self, event)

    def mouseDoubleClickEvent(self, event):
        return interaction.mouseDoubleClickEvent(self, event)
