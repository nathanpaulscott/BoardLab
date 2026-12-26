"""Spreadsheet interchange. Each row carries its own measurement context."""

import csv
from dataclasses import dataclass
from io import StringIO

from boardlab.model.entities import SECTION, SIDE
from boardlab.model.guides import AXES, SIDE_TOP, plane

FIELDS = ("View", "Surface", "Units", "XAlongStringer", "TargetCurve", "X", "Y", "Z")


@dataclass(frozen=True)
class Context:
    units: str
    ruler: str
    target: str
    station: float | None
    legacy_mm: bool = False


def group_key(key: str, meta: Context) -> tuple[str, float | None, str]:
    """Separate both Side targets even when their ruler and units are identical."""
    if key == SIDE:
        return key, None, meta.target
    return key, meta.station, meta.units if meta.station is not None else ""


def encode(groups: dict[tuple[str, float | None, str], tuple[Context, list[complex]]]) -> str:
    """Write decimal readings, independent of rounding in fractional display mode."""
    if not groups:
        raise ValueError("There are no measurements to export.")
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    for (key, _, _), (meta, points) in groups.items():
        view = plane(key)
        for p in points:
            values = dict(zip(AXES[key], (p.real, p.imag)))
            if view == SECTION:
                values["X"] = meta.station
            writer.writerow(
                [
                    view,
                    key if view == SECTION else "",
                    meta.units,
                    meta.ruler,
                    meta.target,
                    *(values.get(axis, "") for axis in "XYZ"),
                ]
            )
    return output.getvalue()


def decode(text: str) -> dict[tuple[str, float | None, str], tuple[Context, list[complex]]] | None:
    """Return None for plain pair input. Reject ambiguous or incomplete groups."""
    rows = csv.reader(StringIO(text.strip().lstrip("\ufeff")), strict=True)
    result: dict[tuple[str, float | None, str], tuple[Context, list[complex]]] = {}
    try:
        header = [s.strip() for s in next(rows, [])]
        if "View" not in header:
            return None
        legacy = "SliceX_mm" in header
        if sorted(header) != sorted((*FIELDS, "SliceX_mm") if legacy else FIELDS):
            raise ValueError("Check the BoardLab CSV header.")
        for i, row in enumerate(rows, 2):
            if not any(s.strip() for s in row):
                continue
            if len(row) != len(header):
                raise ValueError(f"Wrong column count on row {i}.")
            d = dict(zip(header, (s.strip() for s in row)))
            key = d["Surface"] or d["View"]
            if (
                key not in AXES
                or key == SIDE_TOP
                or plane(key) != d["View"]
                or bool(d["Surface"]) != (plane(key) == SECTION)
            ):
                raise ValueError(f"Unknown view or surface on row {i}.")
            # Earlier exports put projected X in a separate millimetre column.
            station = None
            if plane(key) == SECTION:
                try:
                    station = float(d["SliceX_mm"] if legacy else d.pop("X"))
                except ValueError as ex:
                    raise ValueError(f"Check Slice X on row {i}.") from ex
            elif d.get("SliceX_mm"):
                raise ValueError(f"Unexpected slice position on row {i}.")
            meta = Context(
                d["Units"], d["XAlongStringer"].lower(), d["TargetCurve"], station, legacy
            )
            group, points = result.setdefault(group_key(key, meta), (meta, []))
            if group != meta:
                raise ValueError(f"Conflicting {key} settings on row {i}.")
            if any(d.get(a) for a in "XYZ" if a not in AXES[key]):
                raise ValueError(f"Unexpected coordinate on row {i}.")
            try:
                points.append(complex(*(float(d[a]) for a in AXES[key])))
            except ValueError as ex:
                raise ValueError(f"Check the coordinates on row {i}.") from ex
    except csv.Error as ex:
        raise ValueError(str(ex)) from ex
    if not result:
        raise ValueError("No measurements found.")
    return result
