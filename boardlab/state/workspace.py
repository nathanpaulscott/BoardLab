"""Session state. Only the selection travels with geometry history."""

from dataclasses import dataclass, field

from boardlab.model.board import Board
from boardlab.model.entities import SECTION, SectionPoints, Slice
from boardlab.units import Units

Key = tuple[str, str, int]


@dataclass
class Selection:
    key: Key = (SECTION, "Deck 1", 2)
    station: int = 2
    part: str | None = "anchor"


@dataclass
class Workspace:
    selection: Selection = field(default_factory=Selection)
    hidden: set[tuple[str, str]] = field(default_factory=set)
    profile: SectionPoints | None = None
    preview: Slice | None = None
    before: Board | None = None
    before_view: str | None = None
    scale_preview: float = 1.0

    def clear_before(self) -> None:
        self.before = self.before_view = None


@dataclass
class Preferences:
    units: Units = field(default_factory=Units)
    along_stringer: bool = True
    z_factor: float = 1.0
    line_absolute: bool = False
    line_percent: float = 100.0
    line_points: float = 1.0
    follow_bottom: bool = False
    align: bool = True
    show_fins: bool = True
    fin_guides: bool = True
    default_styles: dict = field(default_factory=dict)
    interpolation: str = "original"
