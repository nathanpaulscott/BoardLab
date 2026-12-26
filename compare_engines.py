"""Compare the current release with an extracted v0.63 directory in isolated Python processes.

Run python compare_engines.py PATH_TO_063 [example.s3dx] [--cad].
Only point this at a local source tree you trust. Input files are read only.
"""

import json
import random
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path


def fingerprint(value):
    """Compare complete numerical records without passing live Python objects."""
    return sha256(repr(value).encode()).hexdigest()


def exercise(path, cad):
    """Run the same deterministic edit sequence in one implementation."""
    if (Path(sys.path[0]) / "boardlab").is_dir():
        from boardlab.io.s3dx import load_s3dx, save_s3dx
        from boardlab.io.shape3d import export_shape
        from boardlab.model.board import Board
        from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP

    else:
        from exchange import export_shape
        from model import APEX, BASE, DECK, SECTION, SIDE, TOP, Board
        from s3dx import load_s3dx, save_s3dx

    def standard_digest(board):
        """Compare retained XML independently of whitespace and omitted roots."""
        from xml.etree import ElementTree as ET

        root = ET.fromstring(export_shape(board).replace(b"Ref. point>", b"Ref_point>"))
        node = root.find("Board")
        # Hardware follows the new underside. Compare board geometry separately.
        for child in list(node):
            if child.tag.startswith("Box_"):
                node.remove(child)
        for tag in (
            "Otl",
            "StrBot",
            "StrDeck",
            "SliceTail",
            "SliceCenter",
            "SliceNose",
            "ProfilTopDef",
        ):
            for child in node.findall(tag):
                node.remove(child)
        return fingerprint(ET.canonicalize(ET.tostring(root), strip_text=True))

    if path == "--demo":
        # Each release reads the same example in its own native schema.
        path = Path(sys.path[0]) / "examples" / "BoardLab_demo.s3dx"
    if path:
        b, _, warning = load_s3dx(Path(path).read_bytes())
        if warning:
            raise ValueError(warning)
    else:
        b = Board()
    rng = random.Random(50628)
    output = {}

    def point(p):
        # Compare geometry and tangents. Schema-specific deletion policy has dedicated tests.
        return tuple(
            getattr(p, field)
            for field in (
                "p",
                "incoming",
                "outgoing",
                "mode",
                "direction",
                "tangent_auto",
                "passive_u",
                "split_incoming",
                "split_outgoing",
            )
        )

    def section(s):
        return (s.x, tuple(point(s.points[n]) for n in b.names))

    def state():
        return (
            b.names,
            [section(s) for s in b.slices],
            [
                (n, v, v in b.longitudinal[n].editable, tuple(map(point, b.curve(n, v))))
                for n in b.names
                for v in (TOP, SIDE)
                if v != TOP or n not in (BASE, DECK)
            ],
        )

    def checkpoint(label):
        output[label] = fingerprint(state())

    def sample(label):
        start = time.perf_counter()
        sections = [section(b.section_at(i * b.length / 1000)) for i in range(1001)]
        output[label] = fingerprint(sections)
        print(
            label,
            round(time.perf_counter() - start, 3),
            "seconds including extraction",
            file=sys.stderr,
        )

    checkpoint("initial")
    sample("before")
    output["original standard XML"] = standard_digest(b)
    if cad:
        from io import BytesIO
        from zipfile import ZipFile

        if (Path(sys.path[0]) / "boardlab").is_dir():
            from boardlab.io.freecad_export import export_fc
        else:
            from freecad_export import export_fc

        for mode in range(3):
            with ZipFile(BytesIO(export_fc(b, mode, n=9, m=12, nx=20, segments=4))) as archive:
                output[f"CAD {mode}"] = {
                    k: sha256(archive.read(k)).hexdigest()
                    for k in archive.namelist()
                    if k.endswith((".brp", ".bms"))
                }
    b.insert_longitudinal_curve("Deck 1", "Test extra", 0.45)
    checkpoint("curve added")
    idx = b.insert_slice(b.length * 0.375)
    checkpoint("slice added")
    b.remove_slice(idx)
    checkpoint("slice removed")
    b.remove_longitudinal_curve("Test extra")
    checkpoint("curve removed")
    idx = b.insert_projection_knot(APEX, TOP, b.length * 0.62)
    checkpoint("knot added")
    b.remove_projection_knot(APEX, TOP, idx)
    checkpoint("knot removed")
    for i in range(500):
        if i % 50 == 0:
            b.set_projection_editable("Rail", TOP, i % 100 == 0)
        v, n = rng.choice(
            [
                (SECTION, "Rail"),
                (SECTION, "Deck 1"),
                (TOP, APEX),
                (SIDE, BASE),
                (SIDE, DECK),
                (TOP, "Rail") if i % 100 < 50 else (SECTION, APEX),
            ]
        )
        size = len(b.slices) if v == SECTION else len(b.curve(n, v))
        key = (v, n, rng.randrange(1, size - 1))
        chain, j = b.chain(*key)
        p = chain[j]
        part = rng.choice(["anchor", "incoming", "outgoing"])
        if p.at(part) is None:
            part = "anchor"
        target = p.at(part) + complex(rng.uniform(-0.1, 0.1), rng.uniform(-0.1, 0.1))
        b.change(key, part, target)
        checkpoint(f"edit {i}")
    sample("after")
    output["edited standard XML"] = standard_digest(b)
    raw = save_s3dx(b)
    b, _, warning = load_s3dx(raw)
    if warning:
        raise ValueError(warning)
    checkpoint("reopened")
    return output


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        sys.path.insert(0, sys.argv[2])
        print(json.dumps(exercise(sys.argv[3], "--cad" in sys.argv)))
    else:
        args = [a for a in sys.argv[1:] if a != "--cad"]
        roots = [Path(args[0]).resolve(), Path(__file__).resolve().parent]
        if roots[0] == roots[1] or not (roots[0] / "model.py").is_file():
            raise SystemExit("Supply the original directory containing model.py")
        for path in ["", *args[1:]]:
            results = []
            for root in roots:
                print("Checking", root, path or "template", flush=True)
                cmd = [sys.executable, "-I", __file__, "--worker", str(root), path]
                if "--cad" in sys.argv:
                    cmd.append("--cad")
                results.append(json.loads(subprocess.check_output(cmd)))
            old, new = results
            mismatch = [key for key in old if old[key] != new.get(key)]
            if mismatch:
                raise SystemExit(f"{len(mismatch)} differences. First five {mismatch[:5]}")
            print(len(old), "matching checkpoints")
