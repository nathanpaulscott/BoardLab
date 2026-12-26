"""The optional native XML block and two-column clipboard/CSV interchange."""

import csv
from io import StringIO
from xml.etree import ElementTree as ET

from boardlab.model.guides import AXES, checked


def store(model, sets):
    if not sets:
        return
    group = ET.SubElement(model, "GuidePoints")
    for key in AXES:
        if key in sets:
            row = ET.SubElement(group, "Set", name=key)
            x, y = AXES[key].lower()
            for p in checked(key, sets[key]):
                ET.SubElement(row, "Point", {x: repr(float(p.real)), y: repr(float(p.imag))})


def restore(model):
    result = {}
    for row in model.findall("GuidePoints/Set"):
        key = row.attrib["name"]
        if key in result:
            raise ValueError("Repeated measurement set")
        x, y = AXES[key].lower()
        points = tuple(
            complex(float(p.attrib[x]), float(p.attrib[y])) for p in row.findall("Point")
        )
        if points:
            result[key] = checked(key, points)
    return result


def parse_pairs(text: str, key: str, units) -> tuple[complex, ...]:
    """Validate the entire replacement before touching the working measurements."""
    text = text.strip().lstrip("\ufeff")
    if text.startswith("("):
        import re

        text = re.sub(r"\)\s*,?\s*\(", "\n", text.strip("()"))
    delimiter = "\t" if "\t" in text else ";" if ";" in text else ","
    rows = csv.reader(StringIO(text), delimiter=delimiter, strict=True)
    values = []
    try:
        for i, row in enumerate(rows, 1):
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) != 2:
                raise ValueError(f"Row {i} needs two coordinates")
            if i == 1 and [s.strip().upper() for s in row] == list(AXES[key]):
                continue
            try:
                values.append(complex(units.read(row[0]), units.read(row[1])))
            except ValueError as ex:
                raise ValueError(f"Check the numbers on row {i}.") from ex
    except csv.Error as ex:
        raise ValueError(str(ex)) from ex
    if not values:
        raise ValueError("No coordinate pairs found")
    return checked(key, tuple(values))


def pairs_text(points, units, delimiter=","):
    return "".join(
        f"{p.real / units.factor:.15g}{delimiter}{p.imag / units.factor:.15g}\n" for p in points
    )
