"""Native S3DX projects. Keep exactly one snapshot outside the Shape3D Board.

The standard geometry and editable model have separate change checks. On load, a stale
or invalid extension falls back to readable standard geometry with a warning. Saving
verifies a round trip before the file controller writes bytes.
"""

import re
from hashlib import sha256
from math import isfinite
from xml.etree import ElementTree as ET

from boardlab import __version__
from boardlab.io import fin_exchange, guide_points
from boardlab.io.shape3d import export_shape, parse, read_shape, remember_geometry, xml
from boardlab.model.bezier import ControlPoint, LongitudinalPoint, passive_runs
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, MODES, SIDE, TOP

SCHEMA = "3"
PARTS = ("p", "incoming", "outgoing", "direction", "split_incoming", "split_outgoing")


def digest(node):
    """Compute a canonical XML digest for detecting changes across saves."""
    text = ET.canonicalize(ET.tostring(node, encoding="unicode"), strip_text=True)
    return sha256(text.encode()).hexdigest()


def write_point(parent, p, automatic=False):
    """Store anchor and handle components in the snapshot's native mm coordinates."""
    # Schema 3 readers require this compatibility copy on every point.
    attrs = dict(mode=p.mode, auto=str(int(automatic)))
    if isinstance(p, LongitudinalPoint):
        attrs["preserveOnSliceDeletion"] = str(int(p.preserveOnSliceDeletion))
    if p.passive_u is not None:
        attrs["u"] = repr(p.passive_u)
    for k in PARTS:
        v = getattr(p, k)
        if v is not None:
            attrs[k] = f"{float(v.real)!r} {float(v.imag)!r}"
    return ET.SubElement(parent, "Point", attrs)


def read_point(e, *, longitudinal=False):
    """Read an anchor, relative handles and passive subdivision state in mm."""
    a = e.attrib
    if a["mode"] not in MODES or a["auto"] not in ("0", "1"):
        raise ValueError("Invalid control point settings")
    vectors = {}
    for key in PARTS:
        if key in a:
            x, y = map(float, a[key].split())
            if not isfinite(x) or not isfinite(y):
                raise ValueError("Invalid coordinates")
            vectors[key] = complex(x, y)
    if not {"p", "direction"} <= vectors.keys():
        raise ValueError("Incomplete point")
    fields = dict(
        **vectors,
        mode=a["mode"],
        passive_u=float(a["u"]) if "u" in a else None,
    )
    flag = a.get("preserveOnSliceDeletion")
    if longitudinal:
        if flag not in ("0", "1"):
            raise ValueError("Invalid longitudinal deletion setting")
        return LongitudinalPoint(**fields, preserveOnSliceDeletion=flag == "1")
    if flag is not None:
        raise ValueError("Unexpected deletion setting on a slice point")
    return ControlPoint(**fields)


def snapshot(board, styles):
    """Store only the projections that exist in the geometry engine."""
    model = ET.Element("Model", length=repr(float(board.length)), units="mm")
    curves = ET.SubElement(model, "LongitudinalCurves")
    for feature in board.longitudinal.values():
        node = ET.SubElement(curves, "LongitudinalCurve", name=feature.name, id=feature.id)
        for view in (TOP, SIDE):
            projection = feature.projections.get(view)
            if projection is None:
                continue
            row = ET.SubElement(
                node,
                "Projection",
                view=view,
                editable="true" if projection.editable else "false",
                auto=str(int(projection.tangent_auto)),
            )
            for point in projection.curve:
                write_point(row, point, projection.tangent_auto)
    sections = ET.SubElement(model, "Slices")
    for s in board.slices:
        row = ET.SubElement(sections, "Slice", x=repr(float(s.x)))
        guide_points.store(row, s.guides)
        for name in board.names:
            identity = board.longitudinal[name].id
            write_point(row, s.point_for(identity)).set("curveId", identity)
    fin_exchange.store(model, board.fin_boxes)
    guide_points.store(model, board.guides)
    colors = ET.SubElement(model, "CurveStyles")
    for name in board.names:
        if styles.get(name):
            ET.SubElement(
                colors,
                "Style",
                curveId=board.longitudinal[name].id,
                **{k: str(v) for k, v in styles[name].items()},
            )
    return model


def validate_spans(points):
    """Each passive subspan must carry the two controls used for drawing."""
    for lo, hi in passive_runs(points):
        for i in range(lo, hi):
            if points[i].split_outgoing is None or points[i + 1].split_incoming is None:
                raise ValueError("Missing split control")


def check_positions(xs, length):
    """Both slices and longitudinal knots must run from tail to nose."""
    if len(xs) < 2 or xs[0] != 0 or xs[-1] != length or not all(a < b for a, b in zip(xs, xs[1:])):
        raise ValueError("Invalid longitudinal positions")


def unpack(model):
    """Read schema 3 directly into the engine. XML order defines transverse order.

    Each slice and style references permanent curve IDs. Display names never
    determine the association between a saved point and its curve.
    """
    if model.get("units") != "mm":
        raise ValueError("Expected millimetres")
    nodes = model.findall("LongitudinalCurves/LongitudinalCurve")
    names = [n.attrib["name"] for n in nodes]
    if not names or names[0] != DECK or names[-1] != BASE or APEX not in names:
        raise ValueError("Missing required longitudinal curve")
    ids = {n.attrib["name"]: n.attrib["id"] for n in nodes}
    board = Board.from_layout(float(model.attrib["length"]), names, ids)
    by_id = {identity: name for name, identity in ids.items()}
    for node in nodes:
        feature = board.longitudinal[node.attrib["name"]]
        for row in node.findall("Projection"):
            view = row.attrib["view"]
            editable = {"true": True, "false": False}[row.attrib["editable"]]
            if view in feature.projections or not feature.supports(view):
                raise ValueError("Unexpected projection")
            if not editable and not board.can_toggle(feature.name, view):
                raise ValueError("Invalid permanent projection")
            points = [read_point(p, longitudinal=True) for p in row.findall("Point")]
            check_positions([p.p.real for p in points], board.length)
            validate_spans(points)
            if "auto" in row.attrib:
                automatic = {"1": True, "0": False}[row.attrib["auto"]]
            else:
                # For older native projects never overwrite a single manual arm.
                automatic = all(p.get("auto") == "1" for p in row.findall("Point"))
            feature.define(
                view,
                points,
                editable,
                tangent_auto=automatic and board.can_toggle(feature.name, view),
            )
        if set(feature.projections) != {v for v in (TOP, SIDE) if feature.supports(v)}:
            raise ValueError("Missing projection")
    for row in model.findall("Slices/Slice"):
        points = {}
        for node in row.findall("Point"):
            name = by_id[node.attrib["curveId"]]
            if name in points:
                raise ValueError("Repeated slice point")
            points[name] = read_point(node)
        section = board.make_slice(float(row.attrib["x"]), points)
        section.guides = guide_points.restore(row)
        validate_spans(section.curve)
        board.slices.append(section)
    check_positions([s.x for s in board.slices], board.length)
    styles = {}
    for e in model.findall("CurveStyles/Style"):
        a = e.attrib
        style = styles[by_id[a["curveId"]]] = {}
        if "color" in a and re.fullmatch("#[0-9a-fA-F]{6}", a["color"]):
            style["color"] = a["color"]
        if "width" in a and 0 < float(a["width"]) <= 6:
            style["width"] = float(a["width"])
    board.guides = guide_points.restore(model)
    # Older files had just one pair without a recorded station.
    for surface in ("Upper", "Lower"):
        if surface in board.guides:
            board.slices[len(board.slices) // 2].guides[surface] = board.guides.pop(surface)
    return board, styles


def save_s3dx(board, styles=None, *, along_stringer=None):
    """Return verified S3DX bytes containing one fresh BoardLab snapshot.

    Reopen the generated document and compare slices and longitudinal curves. A warning or
    geometry mismatch raises ValueError before any disk write.
    """
    root = parse(export_shape(board, along_stringer=along_stringer))
    for old in root.findall("BoardLab"):
        root.remove(old)
    model = snapshot(board, styles or {})
    ext = ET.SubElement(
        root,
        "BoardLab",
        version=__version__,
        schema=SCHEMA,
        boardHash=digest(root.find("Board")),
        modelHash=digest(model),
    )
    ext.append(model)
    ET.indent(root, space="\t")
    data = xml(root)
    # Catch incompatible geometry or incomplete snapshots before replacing a file.
    check, _, warning = load_s3dx(data)
    if (
        warning
        or check.guides != board.guides
        or [s.guides for s in check.slices] != [s.guides for s in board.slices]
        or check.fin_boxes != board.fin_boxes
        or check.slices != board.slices
        or check.longitudinal != board.longitudinal
    ):
        raise ValueError("Could not verify the saved board. The previous file is unchanged.")
    return data


def load_s3dx(raw, standard_only=False):
    """Styles are None for an ordinary or recovered Shape3D file.

    Return (board, styles, warning). standard_only ignores the extension even when
    valid. Always parse the standard board first, so recovery never relies on an
    unreadable standard file.
    """
    root = parse(raw)
    standard = root.find("Board")
    if standard is None or standard.find("Couples_0/Bezier3d") is None:
        raise ValueError(
            "No readable Shape3D board geometry. Encrypted S3DX files are unsupported. Open the original unencrypted file."
        )
    extensions = root.findall("BoardLab")
    for ext in extensions:
        root.remove(ext)
    source = xml(root) if extensions else raw
    basic = read_shape(root, source)
    if not extensions or standard_only:
        return basic, None, None
    ext = extensions[0]
    model = ext.find("Model")
    reason = "BoardLab data is damaged or uses an unsupported format."
    if len(extensions) == 1 and ext.get("schema") == SCHEMA and model is not None:
        if ext.get("boardHash") != digest(standard):
            reason = "The Shape3D Board section changed after the BoardLab snapshot was saved."
        elif ext.get("modelHash") == digest(model):
            try:
                board, styles = unpack(model)
                board.fin_boxes = fin_exchange.restore(
                    model, basic.fin_boxes, len(fin_exchange.wrappers(standard))
                )
                board.source = source
                remember_geometry(board)
                return board, styles, None
            except (KeyError, TypeError, ValueError, IndexError, OverflowError):
                pass
    return (
        basic,
        None,
        reason + " Using standard Shape3D data only. Save a new copy to keep the original.",
    )
