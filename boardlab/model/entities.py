"""Board topology. Curve identity is independent of display order and labels."""

from collections.abc import MutableMapping
from dataclasses import dataclass, field
from uuid import uuid4

from boardlab.model.bezier import BezierCurve, ControlPoint

TOP, SECTION, SIDE = "Top", "Slice", "Side"
DECK, BASE, APEX = "Stringer top", "Stringer bottom", "Apex"
CORE = (DECK, "Deck 1", APEX, "Rail", BASE)
STATIONS = ("Tail", "Back", "Middle", "Front", "Nose")
MODES = (
    "Continuous",
    "Angular",
    "Vertical",
    "Horizontal",
    "Fixed angle",
    "Passive",
)
EPS = 0.01


@dataclass
class Projection:
    """An XY or XZ Bézier curve. Editable means it drives a slice coordinate."""

    view: str
    curve: BezierCurve
    editable: bool = False
    # Editing controls who owns the coordinates. Tangent ownership is independent.
    tangent_auto: bool = False
    pending: bool = field(default=False, compare=False, repr=False)


@dataclass
class LongitudinalCurve:
    """One named feature across slices. Each projection has its own knot spacing."""

    name: str
    id: str = field(default_factory=lambda: uuid4().hex)
    projections: dict[str, Projection] = field(default_factory=dict)

    def supports(self, view):
        """A symmetric stringer lies on Y=0 and needs no plan curve."""
        return view == SIDE or (view == TOP and self.name not in (DECK, BASE))

    def define(self, view, points, editable=False, *, tangent_auto=False):
        """Install the projection during import or after rebuilding its geometry."""
        if not self.supports(view):
            raise ValueError("Inapplicable projection")
        self.projections[view] = Projection(view, BezierCurve(points), editable, tangent_auto)

    @property
    def editable(self):
        """Views that drive slice coordinates, derived from projection ownership."""
        return frozenset(v for v, p in self.projections.items() if p.editable)

    def active(self, view):
        """Return the editable curve or None for a locked or absent view."""
        p = self.projections.get(view)
        return p.curve if p and p.editable else None

    def locked_views(self):
        """Yield views whose coordinates are determined by slice points."""
        return (v for v, p in self.projections.items() if not p.editable)


class SectionPoints(MutableMapping):
    """Index transverse control points by curve ID, with name lookup for the UI.

    Keep a local ordered name index so copied profiles and preview slices can
    outlive the board from which they came. Only the topology operations add
    or remove bindings.
    """

    def __init__(self, curves, points):
        self.ids = {n: c.id for n, c in curves.items()}
        self.by_id = {i: points[n] for n, i in self.ids.items()}

    def __iter__(self):
        return iter(self.ids)

    def __len__(self):
        return len(self.ids)

    def __getitem__(self, name):
        return self.by_id[self.ids[name]]

    def __setitem__(self, name, point):
        self.by_id[self.ids[name]] = point

    def __delitem__(self, name):
        del self.by_id[self.ids.pop(name)]

    def bind(self, curves, new_curve, point):
        """Add a point and adopt the board's transverse order."""
        self.ids = {n: c.id for n, c in curves.items()}
        self.by_id[new_curve.id] = point

    def relabel(self, old, new):
        """Change the name index while preserving every point association."""
        self.ids = {new if n == old else n: i for n, i in self.ids.items()}


@dataclass
class Slice:
    """One transverse half-section at projected X, ordered deck to bottom."""

    x: float
    points: SectionPoints
    # Session identity follows geometry snapshots, including insertion and scale.
    guide_id: str = field(default_factory=lambda: uuid4().hex, compare=False, repr=False)
    guides: dict[str, tuple[complex, ...]] = field(default_factory=dict, compare=False, repr=False)

    @property
    def curve(self):
        """Ordered view of the live controls. Topology changes go through Board."""
        return BezierCurve(self.points.values())

    def point_for(self, curve_id) -> ControlPoint:
        """Find the same longitudinal feature at this slice regardless of its name."""
        return self.points.by_id[curve_id]
