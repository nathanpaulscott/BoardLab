"""Session-only image placement in projected millimetres. No pixel or Qt dependencies."""

from cmath import rect
from dataclasses import dataclass, replace
from math import radians
from pathlib import Path

from boardlab.controllers.events import Change, Changes
from boardlab.model.board import Board
from boardlab.model.entities import BASE, SECTION, SIDE, TOP
from boardlab.model.geometry import section_extents

MIN_SIZE = 0.01


@dataclass(frozen=True)
class Placement:
    center: complex
    width: float
    height: float
    angle: float = 0

    @property
    def axis(self) -> complex:
        return rect(1, radians(self.angle))

    def point(self, handle: complex) -> complex:
        """Map handle coordinates (-1, 0, 1 per axis) to the board plane."""
        return (
            self.center
            + self.axis * complex(handle.real * self.width, handle.imag * self.height) / 2
        )

    def dragged(self, handle: complex, delta: complex) -> "Placement":
        """Resolve from the press snapshot. Corners project onto the original diagonal."""
        if not handle:
            return replace(self, center=self.center + delta)
        local = delta / self.axis
        dx, dy = local.real * handle.real, local.imag * handle.imag
        w, h = self.width, self.height
        if handle.real and handle.imag:
            ratio = max(MIN_SIZE / min(w, h), 1 + (w * dx + h * dy) / (w * w + h * h))
            width, height = w * ratio, h * ratio
        else:
            width, height = max(MIN_SIZE, w + dx), max(MIN_SIZE, h + dy)
        shift = complex(handle.real * (width - w), handle.imag * (height - h)) / 2
        return Placement(self.center + self.axis * shift, width, height, self.angle)


def fit_image(board: Board, station: int, view: str, aspect: float) -> Placement:
    """Fit the full image bounds once. No cropping or outline detection."""
    if view == SECTION:
        section = board.slices[station]
        width = 2 * section_extents(section).half_width
        if width < MIN_SIZE:
            width = board.dimensions().width
        base = section.points[BASE].p.imag
        x = 0.0
    elif view in (TOP, SIDE):
        width = board.length
        x = width / 2
        base = 0.0
    else:
        raise ValueError("Unknown image view")
    height = width / aspect
    return Placement(complex(x, 0 if view == TOP else base + height / 2), width, height)


@dataclass(frozen=True)
class Underlay:
    path: Path
    aspect: float
    pose: Placement
    visible: bool = True
    opacity: float = 0.35
    locked: bool = True


@dataclass(frozen=True)
class Drag:
    original: Placement
    handle: complex
    start: complex


class Underlays:
    """Independent layers with one active editing gesture and a shared visibility switch."""

    def __init__(self, changes: Changes) -> None:
        self.changes = changes
        self.layers: dict[str, Underlay] = {}
        self.enabled = True
        self.active: str | None = None
        self.drag: Drag | None = None

    def notify(self) -> None:
        self.changes.emit(Change.IMAGES)

    def displayed(self, view: str) -> bool:
        return self.enabled and view in self.layers and self.layers[view].visible

    def install(self, view: str, path: Path, aspect: float, board: Board, station: int) -> None:
        pose = fit_image(board, station, view, aspect)
        self.layers[view] = Underlay(path, aspect, pose)
        self.enabled = True
        self.edit(view)

    def edit(self, view: str | None) -> None:
        self.drag = None
        self.active = view if view is not None and self.displayed(view) else None
        self.notify()

    def remove(self, view: str | None = None) -> None:
        if view is None:
            self.layers.clear()
        else:
            self.layers.pop(view, None)
        self.edit(None if view is None or view == self.active else self.active)

    def toggle(self) -> None:
        if self.layers:
            self.enabled = not self.enabled
            self.edit(None)

    def show(self, view: str, visible: bool) -> None:
        self.layers[view] = replace(self.layers[view], visible=visible)
        if not visible and self.active == view:
            self.edit(None)
        else:
            self.notify()

    def reset(self, view: str, board: Board, station: int) -> None:
        layer = self.layers[view]
        self.layers[view] = replace(layer, pose=fit_image(board, station, view, layer.aspect))
        self.drag = None
        self.notify()

    def adjust(self, view: str, field: str, value: float) -> None:
        layer = self.layers[view]
        p = layer.pose
        if field == "opacity":
            layer = replace(layer, opacity=max(0.0, min(1.0, value)))
        elif field == "locked":
            layer = replace(layer, locked=bool(value))
        elif field == "x":
            p = replace(p, center=complex(value, p.center.imag))
        elif field == "y":
            p = replace(p, center=complex(p.center.real, value))
        elif field == "width":
            w = max(MIN_SIZE, value)
            p = replace(p, width=w, height=p.height * w / p.width if layer.locked else p.height)
        elif field == "height":
            h = max(MIN_SIZE, value)
            p = replace(p, height=h, width=p.width * h / p.height if layer.locked else p.width)
        elif field == "angle" and view == SIDE:
            p = replace(p, angle=value)
        else:
            raise ValueError("Unsupported image adjustment")
        self.layers[view] = replace(layer, pose=p)
        self.notify()

    def nudge(self, delta: complex) -> None:
        if self.active and not self.drag:
            layer = self.layers[self.active]
            self.layers[self.active] = replace(layer, pose=layer.pose.dragged(0j, delta))
            self.notify()

    def begin(self, handle: complex, start: complex) -> None:
        if self.active:
            self.drag = Drag(self.layers[self.active].pose, handle, start)

    def move(self, current: complex, release: bool = False) -> None:
        d = self.drag
        if self.active and d:
            pose = d.original.dragged(d.handle, current - d.start)
            self.layers[self.active] = replace(self.layers[self.active], pose=pose)
            if release:
                self.drag = None
            self.notify()

    def escape(self) -> None:
        if self.active and self.drag:
            self.layers[self.active] = replace(self.layers[self.active], pose=self.drag.original)
        self.edit(None)
