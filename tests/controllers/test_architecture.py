"""Prevent accidental GUI dependencies, upward imports and module cycles."""

import ast
import subprocess
import sys
import unittest
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Boundaries(unittest.TestCase):
    def test_no_gui_or_third_party_required(self):
        subprocess.run(
            [
                sys.executable,
                "-S",
                "-c",
                """
import sys
from boardlab.application import BoardLabApplication
app=BoardLabApplication()
app.documents.open("examples/BoardLab_demo.s3dx")
app.editing.scale_board(1.05)
app.history.undo()
assert not app.documents.dirty
assert not any(name.startswith(("PySide6","boardlab.views")) for name in sys.modules)
""",
            ],
            cwd=ROOT,
            check=True,
        )

    def test_direction_and_cycles(self):
        layers = {
            "model": set(),
            "units": set(),
            "io": {"model"},
            "state": {"model", "units"},
            "controllers": {"model", "state", "units", "io"},
            "application": {"controllers", "state", "model", "units"},
            "views": {"model", "state", "units", "application", "controllers"},
        }
        graph = TopologicalSorter()
        for path in (ROOT / "boardlab").rglob("*.py"):
            if path.name == "__init__.py":
                continue
            name = ".".join(path.relative_to(ROOT).with_suffix("").parts)
            layer = name.split(".")[1]
            for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
                if isinstance(node, ast.Import):
                    targets = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    self.assertFalse(node.level, name)
                    targets = [node.module]
                    if node.module and node.module.startswith("boardlab"):
                        targets.extend(f"{node.module}.{a.name}" for a in node.names)
                else:
                    continue
                for ref in targets:
                    if layer != "views":
                        self.assertFalse(ref.startswith(("PySide", "PyQt", "shiboken")), name)
                    if not ref.startswith("boardlab.") or ref == "boardlab.__version__":
                        continue
                    other = ref.split(".")[1]
                    self.assertIn(other, layers[layer] | {layer}, f"{name} imports {ref}")
                    if ROOT.joinpath(*ref.split(".")).with_suffix(".py").exists():
                        graph.add(name, ref)
        tuple(graph.static_order())
