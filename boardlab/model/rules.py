"""Editing policy shared by the model, headless clients and desktop reference.

PointRule describes a role. PointConstraints is an immutable answer for a
particular selection, including projection ownership and passive neighbours.
Neither operation writes back to imported geometry or changes tangent ownership.
"""

from dataclasses import dataclass
from types import MappingProxyType

from boardlab.model.entities import APEX, BASE, DECK, MODES, SECTION, SIDE, TOP

Locks = tuple[bool, bool]
LOCKED = (True, True)
FREE = (False, False)
LOCKED_GUIDE = "Enable editing for this projection first."
NEEDS_NEIGHBOURS = "Removing a point or making it passive requires an active point on each side."

MODE_DESCRIPTIONS = MappingProxyType(
    {
        "Continuous": "The handles stay on one line. Turning one keeps the other handle's length.",
        "Angular": "Move each available handle independently.",
        "Vertical": "Move the handle up or down in this view.",
        "Horizontal": "Move the handle left or right in this view.",
        "Fixed angle": "Change length along the existing tangent line.",
        "Passive": "Requires an active point on each side. The point follows the fitted curve "
        "and has no independent handles.",
    }
)


@dataclass(frozen=True)
class PointRule:
    """The reference and the editor use these same roles and allowed modes."""

    label: str
    modes: tuple[str, ...]
    anchor: str
    handles: str
    fixed: Locks = FREE

    def effective_mode(self, point) -> str:
        """Interpret legacy labels for editing without converting solver controls."""
        if self is STRINGER:
            # Earlier files can label an inclined single arm as Continuous.
            arm = point.outgoing or point.incoming
            if point.mode == "Angular" or (arm and abs(arm.imag) > 1e-9):
                return "Angular"
            return "Horizontal"
        if self is TOP_END and point.mode == "Fixed angle" and abs(point.direction.real) < 1e-12:
            # Standard Shape3D stores a vertical Top handle as a fixed angle.
            return "Vertical"
        return point.mode if point.mode in self.modes else self.modes[0]


TOP_END = PointRule(
    "Top · tail and nose",
    ("Angular", "Vertical"),
    "X stays fixed. Move in Y on an editable curve.",
    "One handle. Vertical keeps it at the anchor's X.",
    (True, False),
)
SIDE_END = PointRule(
    "Side · tail and nose",
    ("Angular", "Horizontal"),
    "X stays fixed. Move in Z on an editable curve.",
    "One handle. Horizontal keeps it at the anchor's Z.",
    (True, False),
)
STRINGER = PointRule(
    "Slice · both stringers",
    ("Horizontal", "Angular"),
    "The stringer anchor stays locked in Y and Z.",
    "One handle. Angular lets you adjust Y and Z.",
    LOCKED,
)
SLICE_APEX = PointRule(
    "Slice · Apex",
    ("Vertical",),
    "Top controls Y. Move in Z when Side Edit is off.",
    "Adjust the two vertical lengths independently.",
    (True, False),
)
GUIDE_INTERIOR = PointRule(
    "Top and Side · interior",
    MODES,
    "Enable Edit to move anchors. Passive points slide along the curve.",
    "Keep each handle within the adjoining X interval.",
)
SLICE_INTERIOR = PointRule(
    "Slice · other points",
    MODES,
    "Top Edit locks Y. Side Edit locks Z. Passive points slide only if both are free.",
    "Active handles remain available even when the anchor is locked.",
)
POINT_RULES = (TOP_END, SIDE_END, STRINGER, SLICE_APEX, GUIDE_INTERIOR, SLICE_INTERIOR)

# Traversal runs from the top stringer through Apex to the bottom stringer.
SLICE_ROLES = MappingProxyType(
    {DECK: (STRINGER, 1 + 0j), APEX: (SLICE_APEX, -1j), BASE: (STRINGER, -1 + 0j)}
)


def point_rule(view, name, index, points) -> PointRule:
    """A Slice role follows the feature name. A longitudinal role follows knot order."""
    if view == SECTION:
        return SLICE_ROLES[name][0] if name in SLICE_ROLES else SLICE_INTERIOR
    if index in (0, len(points) - 1):
        return TOP_END if view == TOP else SIDE_END
    return GUIDE_INTERIOR


def can_toggle(board, name, view) -> bool:
    """Only optional projections can transfer axis ownership to or from slices."""
    return (
        view in (TOP, SIDE)
        and name in board.longitudinal
        and name not in (DECK, BASE)
        and (name != APEX or view == SIDE)
    )


def is_editable(board, view, name) -> bool:
    """A locked projection is read-only, while Slice has per-coordinate locks."""
    return view == SECTION or view in board.longitudinal[name].editable


def _anchor_locks(board, view, name, rule) -> Locks:
    if view == SECTION:
        editable = board.longitudinal[name].editable
        y, z = rule.fixed
        return y or TOP in editable, z or SIDE in editable
    return rule.fixed if is_editable(board, view, name) else LOCKED


def projection_locks(board, view, name, index) -> Locks:
    """Ignore passive status when rebuilding a span or writing ownership flags."""
    points = None if view == SECTION else board.curve(name, view)
    return _anchor_locks(board, view, name, point_rule(view, name, index, points))


def _join(points, i, rule, name):
    """One eligibility check for the selector, Passive and Remove."""
    if "Passive" not in rule.modes:
        if rule in (STRINGER, SLICE_APEX):
            return None, f"{name} must remain active in Slice."
        return None, NEEDS_NEIGHBOURS
    lo = next((j for j in range(i - 1, -1, -1) if points[j].mode != "Passive"), None)
    hi = next((j for j in range(i + 1, len(points)) if points[j].mode != "Passive"), None)
    if lo is None or hi is None:
        return None, NEEDS_NEIGHBOURS
    return (lo, hi), None


def join_bounds(points, i, view, name):
    """Find both active neighbours or reject a protected or unsupported join."""
    bounds, reason = _join(points, i, point_rule(view, name, i, points), name)
    if reason:
        raise ValueError(reason)
    return bounds


@dataclass(frozen=True)
class PointConstraints:
    """Point and handle locks use the coordinate order of the selected view."""

    rule: PointRule
    mode: str
    editable: bool
    view: str
    name: str
    anchor: Locks
    can_slide: bool
    incoming: Locks
    outgoing: Locks
    passive_reason: str | None

    @property
    def anchor_locked(self) -> bool:
        """Whether dragging the anchor is completely blocked."""
        return self.anchor == LOCKED and not self.can_slide

    @property
    def slice_axis(self) -> complex | None:
        """Forward axis for a protected Slice point, from deck to bottom."""
        if self.view == SECTION and self.name in SLICE_ROLES:
            return SLICE_ROLES[self.name][1]
        return None

    def locks(self, part: str) -> Locks:
        if part not in ("anchor", "incoming", "outgoing"):
            raise ValueError(f"Unknown point part {part!r}")
        return getattr(self, part)

    @property
    def modes(self) -> tuple[str, ...]:
        """Choices currently available, including reactivation of a passive point."""
        return tuple(mode for mode in self.rule.modes if self.reason(mode) is None)

    def reason(self, mode: str) -> str | None:
        """Explain a blocked mode using the same text as the edit operation."""
        if not self.editable:
            return LOCKED_GUIDE
        if mode == "Passive":
            return self.passive_reason
        if mode not in self.rule.modes:
            return f"Choose {' or '.join(self.rule.modes)}."
        return None

    @property
    def hint(self) -> str:
        if not self.editable:
            return LOCKED_GUIDE
        if "Passive" in self.rule.modes:
            return self.passive_reason or MODE_DESCRIPTIONS["Passive"]
        choices = " or ".join(self.rule.modes)
        return f"{choices}. {self.rule.handles} {self.rule.anchor} {self.passive_reason}"


def resolve(board, view, name, index) -> PointConstraints:
    """Resolve a fresh snapshot so edits and history never leave stale permissions."""
    points, i = board.chain(view, name, index)
    point = points[i]
    rule = point_rule(view, name, i, points)
    mode = rule.effective_mode(point)
    editable = is_editable(board, view, name)
    ownership = _anchor_locks(board, view, name, rule)
    if not editable or mode == "Passive":
        handles = LOCKED
    elif mode == "Fixed angle":
        handles = abs(point.direction.real) < 1e-12, abs(point.direction.imag) < 1e-12
    else:
        handles = mode == "Vertical", mode == "Horizontal"
    _, reason = _join(points, i, rule, name)
    return PointConstraints(
        rule=rule,
        mode=mode,
        editable=editable,
        view=view,
        name=name,
        anchor=LOCKED if mode == "Passive" else ownership,
        can_slide=mode == "Passive" and ownership == FREE,
        incoming=LOCKED if point.incoming is None else handles,
        outgoing=LOCKED if point.outgoing is None else handles,
        passive_reason=reason,
    )
