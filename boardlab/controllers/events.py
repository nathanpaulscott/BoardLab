"""Small synchronous event stream local to one application instance."""

from collections.abc import Callable
from enum import Enum, auto


class Change(Enum):
    GEOMETRY = auto()
    DRAG = auto()
    STRUCTURE = auto()
    DOCUMENT = auto()
    SAVED = auto()
    SELECTION = auto()
    STYLE = auto()
    GHOST = auto()
    GHOST_SIDE = auto()
    IMAGES = auto()
    GUIDES = auto()


class Changes:
    def __init__(self) -> None:
        self.listeners: list[Callable[[Change], None]] = []

    def subscribe(self, listener: Callable[[Change], None]) -> None:
        self.listeners.append(listener)

    def emit(self, kind: Change) -> None:
        for listener in tuple(self.listeners):
            listener(kind)
