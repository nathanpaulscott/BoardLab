"""Shape3D X symmetric half-board exchange. Model coordinates are mm, XML is cm.

This module reads and writes the standard Board geometry. s3dx adds the editable
BoardLab snapshot separately. Preserve source XML where possible because a file may
contain data the editor does not model.
"""

import xml.etree.ElementTree as ET
from math import isfinite
from pathlib import Path

from boardlab.model.bezier import LongitudinalPoint, Point, passive_runs, unit, value
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP

PRIMARY = {(APEX, TOP): "Otl", (BASE, SIDE): "StrBot", (DECK, SIDE): "StrDeck"}
# These are direct Board children only. Keep every actual design projection,
# including slice-driven ones with independently authored tangent data.
OMIT = {*PRIMARY.values(), "SliceTail", "SliceCenter", "SliceNose", "ProfilTopDef"}
NAMES = {BASE: "Stringer Bot", DECK: "Stringer Top"}
PLAN = {TOP: 1, SIDE: 2, SECTION: 3}
GROUPS = ("Control_points", "Tangents_1", "Tangents_2")


def xml(root):
    """Encode a document using the Shape3D character encoding and explicit end tags."""
    return ET.tostring(
        root, encoding="iso-8859-1", xml_declaration=True, short_empty_elements=False
    )


def parse(raw):
    """Parse XML bytes after normalising a legacy tag containing a space."""
    try:
        return ET.fromstring(raw.replace(b"Ref. point>", b"Ref_point>"))
    except ET.ParseError as ex:
        raise ValueError(
            "Cannot read this file. BoardLab needs an unencrypted XML S3DX file."
        ) from ex


def codes(view):
    """Map Shape3D tangent codes to modes in the specified projection."""
    return {
        0: "Angular",
        2: "Continuous",
        16: ("Vertical" if view == SECTION else "Horizontal" if view == TOP else "Fixed angle"),
        32: "Horizontal" if view != TOP else "Fixed angle",
        64: "Fixed angle",
        128: "Passive",
    }


def read_curve(e, view):
    """Decode one cubic chain into model coordinates and relative handle vectors.

    Keep both the supplied split controls and the original parent controls of passive
    runs. Reverse section traversal to follow Board.names order.
    """
    c = e.find(".//Bezier3d")
    if c is None or c.findtext("Degree") != "3":
        raise ValueError("Expected a cubic " + e.tag)

    def group(tag):
        """Yield absolute positions in the requested plane, converting cm to mm."""
        for p in c.findall(tag + "/Polygone3d/Point3d"):
            x, y, z = [float(p.findtext(k)) * 10 for k in "xyz"]
            if not all(map(isfinite, (x, y, z))):
                raise ValueError("Invalid coordinates")
            yield (complex(y, z) if view == SECTION else complex(x, y if view == TOP else z))

    point_type = Point if view == SECTION else LongitudinalPoint
    pts = []
    for j, (a, i, o) in enumerate(zip(*(group(k) for k in GROUPS), strict=True)):
        code = int(c.findtext(f"Tangent_type_point_{j}", "0"))
        mode = codes(view).get(code, "Angular")
        pts.append(point_type(a, i - a, o - a, mode, unit((o - a) or (a - i))))
    if any(pt.mode == "Passive" for pt in pts):
        anchors = c.findall("Control_points/Polygone3d/Point3d")
        inc, out = (list(group(k + "_Passifs")) for k in GROUPS[1:])
        if len(inc) != len(pts) or len(out) != len(pts):
            raise ValueError("Missing passive parent handles in " + e.tag)
        for pt, node in zip(pts, anchors):
            if pt.mode == "Passive":
                pt.passive_u = float(node.findtext("u", "nan"))
                pt.split_incoming, pt.split_outgoing = pt.incoming, pt.outgoing
                pt.incoming = pt.outgoing = None
        for lo, hi in passive_runs(pts):
            a, b = pts[lo], pts[hi]
            a.split_outgoing, b.split_incoming = a.outgoing, b.incoming
            a.outgoing, b.incoming = out[lo] - a.p, inc[hi] - b.p
            a.direction = unit(a.outgoing or -(a.incoming or 0))
            b.direction = unit(b.outgoing or -b.incoming)
    if len(pts) < 2:
        raise ValueError("Too few points in " + e.tag)
    pts[0].incoming = pts[-1].outgoing = None
    if view == SECTION:
        # Reversing traversal exchanges the two arms and reverses the parameter on
        # each parent cubic.
        pts.reverse()
        for p in pts:
            p.incoming, p.outgoing = p.outgoing, p.incoming
            p.split_incoming, p.split_outgoing = p.split_outgoing, p.split_incoming
            if p.passive_u is not None:
                p.passive_u = 1 - p.passive_u
    return pts


def load_shape(raw):
    """Build a Board from symmetric Shape3D XML bytes and retain its source.

    Reconstruct families and station order, supply missing projections and check
    editable guides against saved sections. Reject disagreements over 0.5 mm instead of
    silently moving imported anchors.
    """
    return read_shape(parse(raw), raw)


def read_shape(root, raw):
    """Read an already parsed standard tree and retain its source bytes."""
    b = root.find("Board")
    if b is None or b.findtext("Symmetry") != "6":
        raise ValueError("Expected a symmetric Shape3D X board.")
    rows = [b.find("Couples_" + str(i)) for i in range(int(b.findtext("Number_of_slices")))]
    if len(rows) < 2:
        raise ValueError("Need at least two design sections.")
    first = rows[0].find(".//Bezier3d")
    count = len(first.findall("Control_points/*/Point3d"))
    names = [None] * count
    defs = {}
    for e in b:
        if not e.tag.startswith(("curveDefTop", "curveDefSide")):
            continue
        d = e.find("BezierDef")
        k = int(d.findtext("NpCouple"))
        if not 0 <= k < count:
            raise ValueError("Invalid family index")
        view = TOP if e.tag.startswith("curveDefTop") else SIDE
        defs[k, view] = e
        names[k] = d.findtext("Bezier3d/Name") or names[k]
    names[0], names[-1] = BASE, DECK
    for k in range(1, count - 1):
        flags = int(first.findtext(f"Control_type_point_{k}", "0"))
        if flags & 2:
            names[k] = APEX
        elif flags & 1:
            names[k] = "Rail"
    if APEX not in names:
        raise ValueError("No identifiable apex.")
    for k, n in enumerate(names):
        if not n:
            names[k] = f"Deck {count - 1 - k}" if k > names.index(APEX) else f"Bot {k}"
    if len(set(names)) != count:
        raise ValueError("Duplicate family names.")
    # Prefer the indexed definitions even if a redundant root copy disagrees.
    # A root-only input can still supply a missing primary projection. Force a
    # rewrite on export in that case so stripping the roots never loses geometry.
    complete = True
    for (name, view), tag in PRIMARY.items():
        key = (names.index(name), view)
        if key not in defs:
            if b.find(tag) is None:
                raise ValueError(f"Missing {name} {view} projection.")
            defs[key] = b.find(tag)
            complete = False
    # The summary length and the final section X can be rounded in S3DX.
    outline = read_curve(defs[names.index(APEX), TOP], TOP)
    length = outline[-1].p.real
    board = Board.from_layout(length, names[::-1])
    board.has_primary_definitions = complete
    board.slices = []
    for e in rows:
        x = 10 * float(e.findtext(".//Control_points/*/Point3d/x"))
        pts = read_curve(e, SECTION)
        if abs(pts[0].p.real) > 0.001 or abs(pts[-1].p.real) > 0.001:
            raise ValueError("Off-centre stringer")
        board.slices.append(board.make_slice(x, dict(zip(board.names, pts, strict=True))))

    def check(xs):
        """Check the projected positions against the board endpoints and ordering."""
        if (
            abs(xs[0]) > 0.05
            or abs(xs[-1] - length) > 0.05
            or any(y <= x for x, y in zip(xs, xs[1:]))
        ):
            raise ValueError("Sections and guides must run from tail to nose in increasing X.")

    check([s.x for s in board.slices])
    board.slices[0].x, board.slices[-1].x = 0.0, length
    slice_x = {s.x for s in board.slices}
    for k, n in enumerate(names):
        f = board.longitudinal[n]
        for v in (TOP, SIDE):
            e = defs.get((k, v))
            if e is None:
                continue
            pts = read_curve(e, v)
            check([p.p.real for p in pts])
            pts[0].p = complex(0, pts[0].p.imag)
            pts[-1].p = complex(length, pts[-1].p.imag)
            if not f.supports(v):
                continue
            editable = (n, v) in PRIMARY or e.findtext("BezierDef/Edited") == "1"
            f.define(v, pts, editable)
            # Plain Shape3D has no deletion policy. Match the exact X rule
            # used by projection rebuilds without snapping imported geometry.
            for point in pts:
                point.preserveOnSliceDeletion = point.p.real not in slice_x
    rocker = board.curve(BASE, SIDE)
    # Some older sections use local bottom height zero. Restore absolute Z only when
    # the rocker supplies a measurable offset.
    board.relative_z = all(abs(s.points[BASE].p.imag) < 1e-5 for s in board.slices) and any(
        abs(value(rocker, s.x)) > 0.05 for s in board.slices
    )
    if board.relative_z:
        for s in board.slices:
            for point in s.points.values():
                point.p += 1j * value(rocker, s.x)
    for n, f in board.longitudinal.items():
        for v in (TOP, SIDE):
            if not f.supports(v):
                continue
            if v not in f.projections:
                board.refresh_locked(n, v)
            if (
                v in f.editable
                and max(
                    abs(z.imag - value(f.projections[v].curve, z.real)) for z in board.samples(n, v)
                )
                > 0.5
            ):
                raise ValueError(f"{n} {v} guide disagrees with the saved sections.")
    from boardlab.io.fin_exchange import read_boxes

    board.fin_boxes = read_boxes(board, b)
    board.source = raw
    return board


def field(e, k, v):
    """Find or create a child field, set its text and return the element."""
    child = e.find(k)
    if child is None:
        child = ET.SubElement(e, k)
    child.text = str(v)
    return child


def write_curve(e, pts, v, name="", station=None, flags=None, old=None):
    """Update a standard curve element from a model chain.

    Reuse existing XML for matching geometry, updating point flags if supplied. On
    rewrite, reverse transverse traversal and convert relative handles into absolute
    control coordinates before writing centimetres.
    """
    if old is not None and pts == old and e.find(".//Bezier3d") is not None:
        if flags:
            for j, f in enumerate(flags):
                field(e.find(".//Bezier3d"), f"Control_type_point_{j}", f)
        return
    saved = e.find("Bezier3d")
    aux = saved.find("Tangents_m") if saved is not None else None
    if saved is not None:
        e.remove(saved)
    c = ET.SubElement(e, "Bezier3d")
    plan = PLAN[v]
    sym = 0 if v == SIDE else 6
    for k, val in dict(Name=name, Degree=3, Open=int(v == SIDE), Symmetry=sym, Plan=plan).items():
        field(c, k, val)

    def point(parent, x, y, z):
        """Write one absolute XYZ control, converting millimetres to centimetres."""
        p = ET.SubElement(parent, "Point3d")
        for k, a in zip("xyz", (x, y, z)):
            field(p, k, f"{a / 10:.9f}")

    pts = pts[::-1] if v == SECTION else pts
    sides = ("outgoing", "incoming") if v == SECTION else ("incoming", "outgoing")
    groups = list(zip(GROUPS, ("anchor", *sides)))
    if any(pt.mode == "Passive" for pt in pts):
        groups.extend((tag + "_Passifs", side) for tag, side in groups[1:])
    for tag, part in groups:
        poly = ET.SubElement(ET.SubElement(c, tag), "Polygone3d")
        field(poly, "Nb_of_points", len(pts))
        field(poly, "Open", 1)
        field(poly, "Symmetry", sym)
        point(ET.SubElement(poly, "Symmetry_center"), 0, 0, 0)
        field(poly, "Plan", plan)
        for a in pts:
            z = a.p
            if part != "anchor":
                vector = getattr(a, part) if tag.endswith("_Passifs") else a.segment(part)
                z += vector or 0
            if v == SECTION:
                point(poly, station, z.real, z.imag)
            elif v == SIDE:
                point(poly, z.real, 0, z.imag)
            else:
                point(poly, z.real, z.imag, 0)
            if part == "anchor" and a.passive_u is not None:
                field(
                    poly[-1],
                    "u",
                    repr(1 - a.passive_u if v == SECTION else a.passive_u),
                )
    if aux is not None:
        c.append(aux)
    for j in range(len(pts)):
        field(
            c,
            f"Control_type_point_{j}",
            flags[j] if flags else 32 if j in (0, len(pts) - 1) else 0,
        )
    modes = {mode: code for code, mode in codes(v).items()}
    for j, a in enumerate(pts):
        field(
            c,
            f"Tangent_type_point_{j}",
            modes.get(a.mode, 64 if a.mode == "Vertical" else 0),
        )


def measures(board, b):
    """Translate native dimensions into the Shape3D summary fields."""
    d = board.dimensions()
    for k, val in dict(
        Length=d.length / 10,
        LengthDev=d.developed / 10,
        Width=d.width / 10,
        Thickness=d.thickness / 10,
        Tail_rocker=d.tail_rocker / 10,
        Nose_rocker=d.nose_rocker / 10,
        SurfaceProj=d.area / 100,
        Volume=d.volume / 100000,
    ).items():
        field(b, k, f"{val:.6f}")


def _geometry_key(board):
    """Snapshot the standard geometry fields, excluding local tangent ownership."""

    def chain(points):
        return tuple(
            (p.p, p.incoming, p.outgoing, p.mode, p.passive_u, p.split_incoming, p.split_outgoing)
            for p in points
        )

    return (
        board.length,
        tuple(
            (name, view, p.editable, chain(p.curve))
            for name, feature in board.longitudinal.items()
            for view, p in feature.projections.items()
        ),
        tuple((s.x, chain(s.curve)) for s in board.slices),
    )


def remember_geometry(board):
    """Use the completed import as the comparison point for unedited exports.

    A raw parse only knows the initial handles for missing curves. The selected
    interpolator or a native snapshot can supply different handles on opening
    without the user changing any part of the design or its fin placements.
    """
    board.source_geometry = _geometry_key(board)


def export_shape(board, *, along_stringer=None):
    """A caller without UI preferences retains the source measurement setting.

    Return standard Shape3D XML bytes using the imported source or blank.xml as a
    template. Reuse unchanged source bytes when possible. The native snapshot is added
    separately by s3dx.save_s3dx.
    """
    raw = getattr(board, "source", None)
    root = parse(raw or Path(__file__).with_name("blank.xml").read_bytes())
    original = read_shape(root, raw) if raw else None
    b = root.find("Board")
    # Do this before the unchanged-board shortcut, including native saves.
    removed = [child for child in b if child.tag in OMIT]
    for child in removed:
        b.remove(child)
    flag_changed = False
    if along_stringer is not None:
        flag = "1" if along_stringer else "0"
        flag_changed = b.findtext("StringerMeasurement", "").strip() != flag
        if flag_changed:
            field(b, "StringerMeasurement", flag)
    baseline = getattr(board, "source_geometry", None)
    if original and baseline is None:
        baseline = _geometry_key(original)
    same_geometry = (
        original and original.has_primary_definitions and _geometry_key(board) == baseline
    )
    from boardlab.io.fin_exchange import write_boxes

    boxes_changed = write_boxes(board, b, original, same_geometry)
    if same_geometry:
        # A preference-only change must not regenerate any curves or dimensions.
        return serialize_shape(root) if removed or flag_changed or boxes_changed else raw
    legacy = original and original.relative_z
    if legacy:
        if b.find("VersionNumber") is None:
            b.insert(1, ET.Element("VersionNumber"))
        field(b, "VersionNumber", "9.1.3.4")
    measures(board, b)
    names = board.names[::-1]
    flags = []
    for n in names:
        y, z = board.projection_locks(SECTION, n, 0)
        flags.append(32 + 64 * y + 128 * z + 2 * (n == APEX) + (n == "Rail"))

    old_defs = {}
    for e in list(b):
        if e.tag.startswith(("curveDefTop", "curveDefSide")):
            k = int(e.findtext("BezierDef/NpCouple"))
            old_defs[
                original.names[::-1][k],
                TOP if e.tag.startswith("curveDefTop") else SIDE,
            ] = e
            b.remove(e)
    for v in (TOP, SIDE):
        last = "nbcd" + v
        field(b, last, max(int(b.findtext(last, "0")), len(names) * 3))
        for k, n in enumerate(names):
            if v == TOP and n in (BASE, DECK):
                continue
            tag = "curveDef" + v + str(k)
            e = old_defs.get((n, v))
            if e is None:
                e = ET.Element(tag)
                d = ET.SubElement(e, "BezierDef")
                for key, val in dict(
                    Top=int(v == TOP),
                    NpCouple=k,
                    Edited=0,
                    Displayed=1,
                    DisplayCurvature=0,
                    DisplayCurvatureRadius=0,
                    DisplayCurvatureRadiusDir=0,
                    DisplayGuidelines=0,
                    Color=0,
                    ColorCurvature=255,
                    ColorCurvatureRadius=255,
                    ColorCurvatureRadiusDir=255,
                    ColorGuidelines=65280,
                    DisplayedPlan=0,
                    FixedRelativeTo=-1,
                ).items():
                    field(d, key, val)
                old = None
            else:
                d = e.find("BezierDef")
                e.tag = tag
                old = original.curve(n, v)
            field(d, "NpCouple", k)
            field(d, "Edited", int(v in board.longitudinal[n].editable))
            write_curve(d, board.curve(n, v), v, NAMES.get(n, n), old=old)
            b.insert(list(b).index(b.find(last)) + 1, e)
            last = tag
    old_rows = {}
    for e in list(b):
        if e.tag.startswith("Couples_"):
            s = original.slices[int(e.tag.split("_")[1])]
            old_rows[s.x] = (e, list(s.points.values()))
            b.remove(e)
    last = "Number_of_slices"
    field(b, last, len(board.slices))
    for j, s in enumerate(board.slices):
        tag = f"Couples_{j}"
        e, old = old_rows.get(s.x, (ET.Element(tag), None))
        e.tag = tag
        write_curve(
            e,
            [s.points[n] for n in board.names],
            SECTION,
            "cpl",
            s.x,
            flags,
            None if legacy else old,
        )
        b.insert(list(b).index(b.find(last)) + 1, e)
        last = tag
    ET.indent(root, space="\t")
    return serialize_shape(root)


def serialize_shape(root):
    """Encode the XML and verify that the standard reader can reopen it."""
    data = xml(root)
    load_shape(data)
    return data
