"""Shape3D box templates in cm and BoardLab hardware records in mm."""

from dataclasses import replace
from math import atan, isclose, isfinite
from xml.etree import ElementTree as ET

from boardlab.model.fins import FinBox, half_width

SIZES = {
    "length": "Length",
    "width": "Width",
    "height": "Height",
    "radius": "CornerRadius",
    "fin_length": "FinLength",
    "dx": "PointRefDx",
    "dy": "PointRefDy",
}
NUMBERS = ("x", "offset", "toe", *SIZES)
SUPPORTED = {
    "Style": "3",
    "Style2": "3",
    "Face": "1",
    "FixedTail": "1",
    "RefPointCenter": "0",
    "SymNoseTail": "0",
    "AutoAjusteSurface": "1",
}


def wrappers(b, prefix="Box_"):
    return [e for e in b if e.tag.startswith(prefix) and e.tag[len(prefix) :].isdigit()]


def legacy_reference(e):
    """The parser normalises the old Ref. point tag to Ref_point."""
    ref = e.find("Ref_point/Point3d")
    return ref if ref is not None else e.find("PointRef/Point3d")


def legacy_groups(board, b):
    """Read legacy rear references. The system count can count both hands of a pair."""
    for w in wrappers(b, "Fin_System_"):
        e = w.find("Box")
        if e is None:
            continue
        flags = e.findtext("Even"), e.findtext("Central")
        if flags not in (("1", "0"), ("0", "1")):
            continue
        if any(e.findtext(k, v) != v for k, v in SUPPORTED.items()):
            continue
        ref = legacy_reference(e)
        if ref is None:
            continue
        try:
            pair = flags[0] == "1"
            x, y = (10 * float(ref.findtext(axis)) for axis in "xy")
            if not isfinite(float(ref.findtext("z", "0"))):
                continue
            length, width, height = (
                10 * float(e.findtext(k)) for k in ("Length", "Width", "Height")
            )
            # The old Angle also occurs on centre boxes. Use the plan convergence
            # distance for toe, or an explicit modern yaw if one is available.
            toe = 0.0
            if pair:
                distance = 10 * float(e.findtext("PtConvergence", "0"))
                toe = atan(y / distance) if distance > 0 else float(e.findtext("AngleOz", "0"))
            diameter = float(e.findtext("Diameter", str(width / 10))) * 10
            run = float(e.findtext("C1C2", str((length - width) / 10))) * 10
            f = FinBox(
                e.findtext("Name", "Fin"),
                pair,
                x,
                y,
                toe=toe,
                length=length,
                width=width,
                height=height,
                radius=diameter / 2,
                fin_length=run,
                dx=0.0,
            )
            # Conversion needs an underside for the new centre and tilt fields.
            # Leave unprojectable groups opaque so an unchanged file can still save.
            f.surface(board)
        except (ValueError, TypeError, OverflowError):
            continue
        yield w, f


def read_boxes(board, b):
    """Recognise bottom-mounted style 3 groups. Leave other plugs in source XML."""
    result = []
    items = wrappers(b)
    for i, w in enumerate(items):
        e = w.find("Box")
        if e is None:
            continue

        def mm(tag, e=e):
            return float(e.findtext(tag)) * 10

        try:
            flags = (e.findtext("Even"), e.findtext("Central"))
            if flags not in (("1", "0"), ("0", "1")) or any(
                e.findtext(k, v) != v for k, v in SUPPORTED.items()
            ):
                continue
            pair = flags[0] == "1"
            x = mm("PointRef/Point3d/x")
            y = mm("PointRef/Point3d/y")
            rail = pair and e.findtext("FixedRail") == "1"
            # Retain sub-rounding precision in PointRef when DistRail is rounded.
            offset = half_width(board, x) - y if rail else y
            toe = float(e.findtext("AngleOz", "0"))
            if pair and e.find("PtConvergence") is not None and mm("PtConvergence") > 0:
                angle = atan(y / mm("PtConvergence"))
                if abs(angle - toe) < 0.000051:
                    toe = angle
            f = FinBox(
                e.findtext("Name", "Fin"),
                pair,
                x,
                offset,
                rail,
                toe,
                **{k: mm(v) for k, v in SIZES.items()},
                source_index=i,
            )
            f.validate()
            result.append(f)
        except (ValueError, TypeError, OverflowError):
            continue
    # Indices in the two families are independent. Prefer the modern definition
    # only when it describes the same physical reference, regardless of its name.
    modern = result.copy()
    for i, (_, f) in enumerate(legacy_groups(board, b), len(items)):
        if not any(
            f.pair == g.pair
            and isclose(f.x, g.x, abs_tol=1e-5)
            and isclose(f.offset, g.lateral(board), abs_tol=1e-5)
            for g in modern
        ):
            result.append(replace(f, source_index=i))
    return result


def put(e, k, v):
    child = e.find(k)
    if child is None:
        child = ET.SubElement(e, k)
    child.text = str(v)
    return child


def project(board, f, w):
    """Refresh placement and dimensions while retaining unrelated imported settings."""
    ref, centre, ox, oy = f.surface(board)
    e = w.find("Box")
    if e is None:
        e = ET.SubElement(w, "Box")
        for k, v in {
            "MinVersion": 0,
            "IFixedToBt": -1,
            "FixedNose": 0,
            "FixedCenter": 0,
            "SymNoseTail": 0,
            "DisplayedPlanTop": 1,
            "DisplayedPlanSide": 0,
            "DisplayedPlanCpl": 0,
            "DisplayD3D": 1,
            "DisplayPlanToe": int(f.pair),
            "DisplayPlanConvPt": int(f.pair),
        }.items():
            put(e, k, v)
    for k, v in {
        "Name": f.name,
        "Style2": f.style,
        "Style": f.style,
        "Even": int(f.pair),
        "Central": int(not f.pair),
        "FixedTail": 1,
        "FixedRail": int(f.rail),
        "Face": 1,
        "RefPointCenter": 0,
        "AngleOz": f.toe,
        "AutoAjusteSurface": 1,
        "AngleOx": ox,
        "AngleOy": oy,
        "CutCNC": 0,
    }.items():
        put(e, k, v)
    for k, tag in SIZES.items():
        put(e, tag, getattr(f, k) / 10)
    for tag, dist in (
        ("DistRail", f.offset if f.rail else None),
        ("PtConvergence", f.convergence(board)),
    ):
        if dist is not None:
            put(e, tag, dist / 10)
        elif e.find(tag) is not None:
            e.remove(e.find(tag))
    for tag, xyz in (("PointRef", ref), ("PointCenter", centre)):
        p = e.find(tag + "/Point3d")
        if p is None:
            p = ET.SubElement(ET.SubElement(e, tag), "Point3d")
        for axis, n in zip("xyz", xyz):
            put(p, axis, n / 10)


def equivalent(f, g):
    """Ignore native IDs and numerical noise from cm conversion."""
    return (
        g is not None
        and (f.name, f.rail, f.pair, f.style) == (g.name, g.rail, g.pair, g.style)
        and all(isclose(getattr(f, k), getattr(g, k), abs_tol=1e-7, rel_tol=1e-12) for k in NUMBERS)
    )


def write_boxes(board, b, original, same_geometry):
    """Reuse unedited groups and preserve opaque fittings through renumbering."""
    old = {f.source_index: f for f in original.fin_boxes} if original else {}
    items = wrappers(b)
    legacy = list(legacy_groups(original, b)) if original else []
    if not old and not board.fin_boxes and not legacy:
        return False
    if (
        not legacy
        and same_geometry
        and len(old) == len(board.fin_boxes)
        and all(
            f.source_index == i and equivalent(f, g)
            for f, (i, g) in zip(board.fin_boxes, old.items())
        )
    ):
        return False
    # Migrate managed legacy records exactly once, even on deletion. Keep
    # unknown fittings in their original family and preserve their relative order.
    if legacy:
        for w, _ in legacy:
            b.remove(w)
        remaining = wrappers(b, "Fin_System_")
        for i, w in enumerate(remaining):
            w.tag = f"Fin_System_{i}"
        count = sum(1 + (w.findtext("Box/Even") == "1") for w in remaining)
        put(b, "Nb_of_fins_systems", count)
    groups = []
    for f in board.fin_boxes:
        g = old.get(f.source_index)
        modern = g is not None and 0 <= f.source_index < len(items)
        w = items[f.source_index] if modern else ET.Element("Box_0")
        unchanged = same_geometry and g is not None and equivalent(replace(f, name=g.name), g)
        if unchanged and modern:
            if f.name != g.name:
                put(w.find("Box"), "Name", f.name)
        else:
            project(board, f, w)
            if g and not modern:
                source = legacy[f.source_index - len(items)][0].find("Box")
                target = w.find("Box")
                if unchanged:
                    # Migration adds a centre and tilt. Keep the source reference
                    # height rather than shifting it to the interpolated underside.
                    height = legacy_reference(source).findtext("z")
                    if height is not None:
                        put(target.find("PointRef/Point3d"), "z", height)
                obsolete = {"Ref_point", "Angle", "C1C2", "Diameter", "PtConvergence", "DistRail"}
                for child in source:
                    if child.tag not in obsolete and target.find(child.tag) is None:
                        target.append(child)
        groups.append(w)
    # Fill existing managed slots first. Unknown plug types retain their order.
    it = iter(groups)
    result = [w if i not in old else next(it, None) for i, w in enumerate(items)]
    result = [w for w in result if w is not None] + list(it)
    for w in items:
        b.remove(w)
    count = put(b, "Nb_Boxes", len(result))
    put(b, "NbBoxesFastLoad", len(result))
    start = list(b).index(count) + 1
    for i, w in enumerate(result):
        w.tag = f"Box_{i}"
        b.insert(start + i, w)
    return True


def store(model, boxes):
    """Store inputs once per group. Heights and convergence are derived."""
    group = ET.SubElement(model, "FinBoxes")
    for f in boxes:
        ET.SubElement(
            group,
            "FinBox",
            id=f.id,
            name=f.name,
            style=str(f.style),
            pair=str(int(f.pair)),
            rail=str(int(f.rail)),
            **{k: repr(float(getattr(f, k))) for k in NUMBERS},
        )


def restore(model, standard, modern_slots):
    """Reconnect native identities to the current standard XML slots after deletions."""
    if model.find("FinBoxes") is None:
        raise ValueError("Missing native FinBoxes section")
    rows = model.findall("FinBoxes/FinBox")
    # Older native snapshots only knew about Box_N. Their source can still
    # contain legacy systems, which read_boxes appends after all modern groups.
    extra = []
    if len(rows) < len(standard):
        extra = [f for f in standard if f.source_index >= modern_slots]
        standard = [f for f in standard if f.source_index < modern_slots]
    result = []
    for e, g in zip(rows, standard, strict=True):
        f = FinBox(
            e.attrib["name"],
            bool(int(e.attrib["pair"])),
            rail=bool(int(e.attrib["rail"])),
            style=int(e.attrib["style"]),
            id=e.attrib["id"],
            source_index=g.source_index,
            **{k: float(e.attrib[k]) for k in NUMBERS},
        )
        f.validate()
        if any(other.id == f.id for other in result):
            raise ValueError("Duplicate fin box ID")
        result.append(f)
    return result + extra
