"""Translate complete measurement files into validated, reversible guide edits."""

from dataclasses import dataclass, field
from math import isfinite

from boardlab.io import guide_csv
from boardlab.model.board import Board
from boardlab.model.entities import SECTION
from boardlab.model.guides import FIT_TARGETS, checked, plane, series_key
from boardlab.model.measurements import stringer
from boardlab.units import DENOMINATORS, Units


@dataclass
class Entry:
    """Only supplied fields participate in an edit and its inverse."""

    points: dict[str, tuple[complex, ...]]
    rulers: dict[str, bool] = field(default_factory=dict)
    units: dict[str, Units | None] = field(default_factory=dict)
    targets: dict[str, str] = field(default_factory=dict)
    station: str | None = None
    substitution: tuple[float, float] | None = None


def unit_code(units: Units) -> str:
    return f"in/{units.denominator}" if units.kind == 3 else units.symbol


def prepare(board: Board, text: str) -> Entry | None:
    """Resolve every target and each Slice station before changing state."""
    groups = guide_csv.decode(text)
    if groups is None:
        return None
    entry = Entry({})
    formats = {
        unit_code(u): u for u in [Units(), Units(1), Units(2), *(Units(3, d) for d in DENOMINATORS)]
    }
    assigned: dict[str, float] = {}
    for (key, _, _), (meta, points) in groups.items():
        if meta.units not in formats:
            raise ValueError(f"Unknown {key} units.")
        units = formats[meta.units]
        ref = key
        values = checked(key, tuple(p * units.factor for p in points))
        if plane(key) == SECTION:
            if meta.target or meta.ruler:
                raise ValueError("Leave TargetCurve and XAlongStringer blank for Slice.")
            if meta.station is None:
                raise ValueError("Missing Slice X.")
            x = meta.station * (1.0 if meta.legacy_mm else units.factor)
            if not isfinite(x):
                raise ValueError("Slice X must be finite.")
            section = min(board.slices, key=lambda s: abs(s.x - x))
            ref = f"{key}:{section.guide_id}"
            if section.guide_id in assigned and abs(assigned[section.guide_id] - x) > 1e-6:
                raise ValueError("Two different CSV positions map to the same design slice.")
            assigned[section.guide_id] = x
            if entry.station is None:
                entry.station = section.guide_id
            if abs(x - section.x) > 1e-6 and entry.substitution is None:
                entry.substitution = (x, section.x)
        else:
            if meta.ruler not in ("true", "false", "1", "0"):
                raise ValueError(f"Check {key} XAlongStringer.")
            curve = board.longitudinal.get(meta.target)
            if curve is None or key not in curve.editable or meta.target not in FIT_TARGETS[key]:
                raise ValueError(f"Unavailable {key} target: {meta.target}")
            ref = series_key(key, meta.target)
            entry.targets.setdefault(key, meta.target)
            entry.rulers[ref] = meta.ruler in ("true", "1")
            if entry.rulers[ref]:
                ruler = stringer(board)
                values = checked(
                    key, tuple(complex(ruler.projected(p.real), p.imag) for p in values)
                )
        if len(set(values)) != len(values):
            raise ValueError(f"Repeated measurement in {key}.")
        if ref in entry.points:
            raise ValueError(f"Conflicting {key} rows for one slice.")
        entry.units[ref] = units
        entry.points[ref] = values
    return entry
