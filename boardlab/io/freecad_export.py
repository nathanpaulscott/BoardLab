"""FCStd export using the supplied Shape3D_Export BREP writer and surface builder.

export_fc is the entry point. Solid modes use a fitted surface and Open CASCADE
geometry. Mesh mode samples sections directly. Both produce an in-memory FCStd archive
for file_menu to write.
"""

import struct
import xml.etree.ElementTree as ET

import numpy as np
from OCP.BRep import BRep_Builder
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeSolid,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Sewing,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepLib import BRepLib
from OCP.Geom import Geom_BezierCurve, Geom_BSplineCurve, Geom_BSplineSurface
from OCP.gp import gp_Pnt
from OCP.TColgp import TColgp_Array1OfPnt, TColgp_Array2OfPnt
from OCP.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
from OCP.TopAbs import TopAbs_SHELL, TopAbs_SOLID
from OCP.TopoDS import TopoDS, TopoDS_Compound
from scipy.interpolate import make_interp_spline

from boardlab.model.bezier import cubic


def require(ok, message):
    """Raise a user-facing validation error if a CAD precondition fails."""
    if not ok:
        raise ValueError(message)


def array(values, integer=False):
    """Copy scalar values into a one-based Open CASCADE integer or real array."""
    kind = TColStd_Array1OfInteger if integer else TColStd_Array1OfReal
    result = kind(1, len(values))
    for i, v in enumerate(values, 1):
        result.SetValue(i, int(v) if integer else float(v))
    return result


def build(spline):
    """One tensor-product B-spline face per mirrored cubic strip, plus end caps."""
    knots, mult = np.unique(spline.t, return_counts=True)
    sew = BRepBuilderAPI_Sewing(1e-5)
    caps = [BRepBuilderAPI_MakeWire(), BRepBuilderAPI_MakeWire()]
    for sign in (1, -1):
        strips = spline.c.transpose(1, 0, 2, 3)
        for strip in strips[::sign]:
            poles = TColgp_Array2OfPnt(1, len(strip), 1, 4)
            for i, row in enumerate(strip[:, ::sign], 1):
                for j, (x, y, z) in enumerate(row, 1):
                    poles.SetValue(i, j, gp_Pnt(x, sign * y, z))
            surf = Geom_BSplineSurface(
                poles,
                array(knots),
                array([0, 1]),
                array(mult, True),
                array([4, 4], True),
                3,
                3,
            )
            sew.Add(BRepBuilderAPI_MakeFace(surf, 1e-7).Face())
            for cap, t in zip(caps, (knots[0], knots[-1])):
                cap.Add(BRepBuilderAPI_MakeEdge(surf.UIso(float(t))).Edge())
    for cap in caps:
        sew.Add(BRepBuilderAPI_MakeFace(cap.Wire(), True).Face())
    sew.Perform()
    shell = sew.SewedShape()
    require(
        shell.ShapeType() == TopAbs_SHELL and sew.NbFreeEdges() == 0,
        "Surface stitching failed. No closed shell.",
    )
    solid = BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(shell)).Solid()
    require(BRepLib.OrientClosedSolid_s(solid), "Could not orient solid.")
    return solid


def compound(items):
    """Combine shapes into an Open CASCADE compound for one document object."""
    bb = BRep_Builder()
    comp = TopoDS_Compound()
    bb.MakeCompound(comp)
    for item in items:
        bb.Add(comp, item)
    return comp


def poles(points):
    """Convert XYZ triples to a one-based Open CASCADE control-point array."""
    a = TColgp_Array1OfPnt(1, len(points))
    for j, v in enumerate(points, 1):
        a.SetValue(j, gp_Pnt(*v))
    return a


def make_project(assembly, title, length):
    """Write FreeCAD XML and Open CASCADE BREP directly, without starting FreeCAD."""
    import zipfile
    from io import BytesIO

    from OCP.BRepTools import BRepTools

    add = ET.SubElement
    doc = ET.Element("Document", SchemaVersion="4", ProgramVersion="1.0R", FileVersion="1")
    gui = ET.Element("Document", SchemaVersion="1", HasExpansion="1")
    add(gui, "Expand")
    views = add(gui, "ViewProviderData")
    props = add(doc, "Properties", Count="1", TransientCount="0")
    objects = add(doc, "Objects")
    data = add(doc, "ObjectData")
    files = {}

    def prop(block, name, kind, field, value, **extra):
        """Append a typed FreeCAD property and its value to an XML block."""
        item = add(block, "Property", name=name, type="App::Property" + kind, **extra)
        add(item, field, value=str(value))

    prop(props, "Label", "String", "String", title)

    def write(node, parent=None, enabled=True):
        """Emit document objects and display data for the assembly hierarchy."""
        group = "children" in node
        number = len(objects) + 1
        key = ("Group" if group else "Feature") + f"{number:04d}"
        label = node["name"]
        if parent is not None:
            add(parent, "Link", value=key)
        visible = enabled and node["show"]
        add(
            objects,
            "Object",
            type=(
                "App::DocumentObjectGroup"
                if group
                else ("Mesh::Feature" if "mesh" in node else "Part::Feature")
            ),
            name=key,
            id=str(number),
        )
        obj = add(data, "Object", name=key)
        if group:
            obj.set("Extensions", "True")
            add(
                add(obj, "Extensions", Count="1"),
                "Extension",
                type="App::GroupExtension",
                name="GroupExtension",
            )
        p = add(obj, "Properties", TransientCount="0")
        prop(p, "Label", "String", "String", label)
        prop(p, "Visibility", "Bool", "Bool", str(visible).lower(), status="648")
        v = add(
            add(views, "ViewProvider", name=key, expanded="0", treeRank=str(number)),
            "Properties",
            TransientCount="0",
        )
        prop(v, "Visibility", "Bool", "Bool", str(visible).lower(), status="1")
        if group:
            links = add(
                add(p, "Property", name="Group", type="App::PropertyLinkList"),
                "LinkList",
            )
            for sub in node.get("children", []):
                write(sub, links, visible)
            links.set("count", str(len(links)))
        elif "mesh" in node:
            add(
                add(p, "Property", name="Mesh", type="Mesh::PropertyMeshKernel"),
                "Mesh",
                file="MeshKernel.bms",
            )
            files["MeshKernel.bms"] = node["mesh"]
            prop(v, "DisplayMode", "Enumeration", "Integer", 0)
        else:
            shape = assembly.geometry[id(node)]
            filename = key + ".Shape.brp"
            add(
                add(p, "Property", name="Shape", type="Part::PropertyPartShape"),
                "Part",
                file=filename,
            )
            stream = BytesIO()
            BRepTools.Write_s(shape, stream)
            files[filename] = stream.getvalue()
            r, g, b = node["rgb"]
            rgb = (r << 24) | (g << 16) | (b << 8) | 255
            solid = shape.ShapeType() == TopAbs_SOLID
            # Shading for both faces. Directional lights are application preferences.
            prop(v, "Lighting", "Enumeration", "Integer", 1)
            prop(v, "DisplayMode", "Enumeration", "Integer", int(solid))
            prop(v, "AngularDeflection", "Angle", "Float", 2.0)
            prop(v, "Deviation", "FloatConstraint", "Float", 0.01)
            prop(v, "LineColor", "Color", "PropertyColor", 421075455 if solid else rgb)
            prop(v, "PointColor", "Color", "PropertyColor", 421075455)
            prop(v, "PointSize", "FloatConstraint", "Float", 2)
            prop(v, "LineWidth", "FloatConstraint", "Float", 1.0)
            if solid:
                add(
                    add(
                        v,
                        "Property",
                        name="ShapeAppearance",
                        type="App::PropertyMaterialList",
                    ),
                    "MaterialList",
                    file="ShapeAppearance",
                    version="3",
                )
                # Native v3 material record copied from the supplied twin project.
                files["ShapeAppearance"] = bytes.fromhex(
                    "0100000000555555ffecefef00888888000000006666663f0000000000000000000000002400000037663966643733622d353063392d343164382d623762322d353735613033306331656562"
                )
        p.set("Count", str(len(p)))
        v.set("Count", str(len(v)))

    for node in assembly.tree["children"]:
        write(node)
    for block in (objects, data, views):
        block.set("Count", str(len(block)))
    # Match the example's original orthographic orientation. Scale framing
    # and clipping to board length, keeping the same relative focal point.
    ratio = length / 1864.43001
    add(
        gui,
        "Camera",
        settings=f"""OrthographicCamera {{
 viewportMapping ADJUST_CAMERA
 position {931.24097 * ratio} {0.22609097 * ratio} {57.791191 * ratio}
 orientation 0.49192512 -0.62716824 -0.6038788 2.2370694
 nearDistance {-969.32245 * ratio}
 farDistance {971.32544 * ratio}
 aspectRatio 1
 focalDistance {ratio}
 height {1940.0006 * ratio}
}}""",
    )
    files["GuiDocument.xml"] = ET.tostring(gui, encoding="utf-8", xml_declaration=True)
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Document.xml", ET.tostring(doc, encoding="utf-8", xml_declaration=True))
        for name, raw in files.items():
            z.writestr(name, raw)
    return buf.getvalue()


class Assembly:
    """Collect object hierarchy and geometry for the FCStd writer.

    Tree nodes hold display properties. A separate mapping associates a node's identity
    with its Open CASCADE shape for BREP serialisation.
    """

    def __init__(self):
        """Create an empty document tree and shape lookup."""
        self.tree = {"children": []}
        self.geometry = {}

    def add(self, name, shape=None, color=(230, 230, 230), parent=None, show=True):
        """Add a shape or group under parent and return its mutable tree node."""
        node = dict(name=name, rgb=color, show=show)
        (parent or self.tree)["children"].append(node)
        if shape is None:
            node["children"] = []
        else:
            self.geometry[id(node)] = shape
        return node


def net(board, x):
    """Return a half-section array indexed by span, cubic control and XYZ."""
    s = board.section_at(float(x))
    p = [s.points[n] for n in board.names]
    return np.array([[(s.x, z.real, z.imag) for z in cubic(a, b)] for a, b in zip(p, p[1:])])


def rail(data, t):
    """Evaluate a transverse position across stations using span index plus fraction."""
    k = min(int(t), data.shape[1] - 1)
    t -= k
    u = 1 - t
    return np.array([u**3, 3 * t * u * u, 3 * t * t * u, t**3]) @ data[:, k]


def skin(board, nx, segments):
    """Native little-endian MeshKernel. Open at both ends, shared stringer vertices."""
    x = board.length * (1 - np.cos(np.linspace(0, np.pi, nx))) / 2
    data = np.array([net(board, q) for q in x])
    count = segments * data.shape[1]
    half = np.stack([rail(data, j / segments) for j in range(count + 1)], axis=1)
    points = (
        np.concatenate((half, half[:, -2:0:-1] * [1, -1, 1]), axis=1).reshape(-1, 3).astype("<f4")
    )
    m = count * 2
    # Each pair of triangles shares the diagonal from (i+1,j) to (i,j+1).
    a = np.arange((nx - 1) * m)
    b = a + 1 - m * ((a + 1) % m == 0)
    prev = a - 1 + m * (a % m == 0)
    faces = np.empty((len(a) * 2, 6), dtype="<i4")
    faces[::2] = np.column_stack(
        (a, a + m, b, 2 * prev + 1, 2 * a + 1, np.where(a < m, -1, 2 * (a - m) + 1))
    )
    faces[1::2] = np.column_stack(
        (a + m, b + m, b, np.where(a + m >= len(a), -1, 2 * (a + m)), 2 * b, 2 * a)
    )
    bounds = np.stack((points.min(axis=0), points.max(axis=0)), axis=1)
    return (
        struct.pack("<II", 0xA0B0C0D0, 65536)
        + b"MESH-" * 51
        + b"\n"
        + struct.pack("<II", len(points), len(faces))
        + points.tobytes()
        + faces.tobytes()
        + bounds.tobytes()
    )


def arc_points(strip, fractions):
    """Evaluate fixed fractions of transverse arc length on each cubic.

    Invert a sampled length table, then evaluate the actual cubic at the
    interpolated parameter. A collapsed section has a single shared point.
    """
    t = np.linspace(0.0, 1.0, 257)
    r = 1 - t
    basis = np.stack((r**3, 3 * t * r * r, 3 * t * t * r, t**3), axis=1)
    samples = basis @ strip[:, :, 1:]
    lengths = np.linalg.norm(np.diff(samples, axis=1), axis=2)
    cumulative = np.cumsum(lengths, axis=1)
    distances = np.pad(cumulative, ((0, 0), (1, 0)))
    params = np.array(
        [np.interp(fractions * d[-1], d, t) if d[-1] > 1e-10 else fractions for d in distances]
    )
    r = 1 - params
    weights = np.stack((r**3, 3 * params * r * r, 3 * params**2 * r, params**3), axis=-1)
    return weights @ strip


def interior_tracks(fit, k, intervals, tolerance=0.002):
    """Refine longitudinal splines against the fixed surface, in mm."""
    fractions = np.arange(1, intervals) / intervals
    u = np.unique(fit.t)

    def evaluate(q):
        """Sample interior arc-length tracks at the requested longitudinal parameters."""
        return arc_points(fit(q)[:, k], fractions)

    points = evaluate(u)
    for _ in range(12):
        curves = make_interp_spline(u, points, k=3)
        # Check quarter points too, since the error can reverse at midspan.
        probes = (u[:-1, None] + np.diff(u)[:, None] * np.array([0.25, 0.5, 0.75])).ravel()
        actual = evaluate(probes)
        errors = np.linalg.norm(curves(probes) - actual, axis=-1)
        refine = errors.reshape(len(u) - 1, -1).max(axis=1) > tolerance
        if not refine.any():
            return curves
        indices = 3 * np.flatnonzero(refine) + 1
        u = np.r_[u, probes[indices]]
        points = np.concatenate((points, actual[indices]))
        order = np.argsort(u)
        u, points = u[order], points[order]
    raise ValueError(
        "Dense curves did not converge. Check for collapsed or crossing section spans."
    )


def dense_tracks(fit, names, count):
    """Yield knots, control poles and labels. Keep guide boundaries exact."""
    # For fewer lines than guides, retain both stringers and select a subset.
    if count == len(names):
        for k, name in enumerate(names):
            yield fit.t, rail(fit.c, k), name
        return
    if count < len(names):
        from boardlab.model.entities import APEX

        selected = {0, names.index(APEX), len(names) - 1}
        while len(selected) < count:
            selected.add(max(range(len(names)), key=lambda j: min(abs(i - j) for i in selected)))
        for k in sorted(selected):
            yield fit.t, rail(fit.c, k), names[k]
        return
    # Weight each span by its average physical length along the board.
    sections = fit(np.arccos(np.linspace(1.0, -1.0, 65)))
    t = np.linspace(0.0, 1.0, 33)
    r = 1 - t
    basis = np.stack((r**3, 3 * t * r * r, 3 * t * t * r, t**3), axis=1)
    xyz = basis @ sections
    widths = np.linalg.norm(np.diff(xyz, axis=2), axis=-1).sum(axis=2).mean(axis=0)
    intervals = np.ones(len(widths), dtype=int)
    for _ in range(count - len(names)):
        intervals[np.argmax(widths / (intervals + 0.5))] += 1
    for k, num in enumerate(intervals):
        yield fit.t, rail(fit.c, k), names[k]
        if num > 1:
            curves = interior_tracks(fit, k, num)
            for j, pts in enumerate(curves.c.transpose(1, 0, 2), 1):
                yield curves.t, pts, f"{names[k]} to {names[k + 1]}  {j}/{num}"
    yield fit.t, rail(fit.c, len(names) - 1), names[-1]


def surface_fit(board):
    """Interpolate section control nets on a longitudinal cosine grid.

    Include exact design station positions alongside samples concentrated near both
    ends. The spline parameter is an angle, not projected X in mm.
    """
    exact = np.unique(np.clip([s.x for s in board.slices], 0, board.length))
    fixed = np.arccos(1 - 2 * exact / board.length)
    grid = np.linspace(0, np.pi, 161)
    u = np.sort(np.r_[fixed, grid[np.min(abs(grid[:, None] - fixed), axis=1) > 0.001]])
    x = board.length * (1 - np.cos(u)) / 2
    x[np.searchsorted(u, fixed)] = exact
    data = np.array([net(board, q) for q in x])
    fit = make_interp_spline(u, data, k=3)
    fit.c[1, ..., 0] = 0
    fit.c[-2, ..., 0] = board.length
    return fit


def export_fc(board, mode=0, n=20, m=50, nx=161, segments=12, title="BoardLab"):
    """Return a FreeCAD document as bytes for the requested representation.

    Mode 0 uses a solid with design curves. Mode 1 uses a solid with n longitudinal
    tracks and m sections. Mode 2 creates an open mesh using nx longitudinal samples
    and segments subdivisions per transverse span.
    """
    a = Assembly()
    if mode == 2:
        node = a.add("Board skin")
        del node["children"]
        node["mesh"] = skin(board, nx, segments)
        return make_project(a, title, board.length)
    xs = [s.x for s in board.slices] if mode == 0 else np.linspace(0, board.length, m)
    fit = surface_fit(board)
    shape = build(fit)
    require(
        BRepCheck_Analyzer(shape).IsValid(),
        "Invalid solid. Inspect sections or export a mesh.",
    )
    a.add("Board solid", shape)
    group = a.add("Longitudinal curves")
    count = len(board.names) if mode == 0 else n
    for j, (knot_vector, pts, label) in enumerate(dense_tracks(fit, board.names, count)):
        knots, mult = np.unique(knot_vector, return_counts=True)
        edges = []
        for sign in [1] if j in (0, count - 1) else [1, -1]:
            curve = Geom_BSplineCurve(poles(pts * [1, sign, 1]), array(knots), array(mult, True), 3)
            edges.append(BRepBuilderAPI_MakeEdge(curve).Edge())
        a.add(
            label if mode == 0 else f"Line {j + 1}   {label}",
            compound(edges),
            (45, 160, 185),
            group,
        )
    group = a.add("Sections")
    # Evaluate dense sections on the same fitted surface as the solid.
    for j, q in enumerate(xs):
        edges = []
        if mode == 0:
            section = net(board, q)
        else:
            lo, hi = 0.0, np.pi
            for _ in range(40):
                mid = (lo + hi) / 2
                if fit(mid)[0, 0, 0] < q:
                    lo = mid
                else:
                    hi = mid
            section = fit(0 if q == 0 else np.pi if q == board.length else (lo + hi) / 2)
        for strip in section:
            for sign in (1, -1):
                edge = Geom_BezierCurve(poles(strip * [1, sign, 1]))
                edges.append(BRepBuilderAPI_MakeEdge(edge).Edge())
        a.add(f"Slice {j + 1}   X {q:.3f} mm", compound(edges), (210, 110, 55), group)
    return make_project(a, title, board.length)
