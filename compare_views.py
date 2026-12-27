"""Compare actual widget pixels in two trusted source trees under the same Qt runtime."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


def frames(root: Path) -> dict[str, str]:
    sys.path.insert(0, str(root))
    from PySide6.QtWidgets import QApplication

    if (root / "boardlab").is_dir():
        from boardlab.model.board import Board
        from boardlab.views.main_window import Editor
    else:
        from editor import Editor
    app = QApplication([])
    editor = Editor(initial_board=Board()) if (root / "boardlab").is_dir() else Editor()
    # Compare the shared layout against v0.63, which predates the Images button.
    if hasattr(editor, "image_tools"):
        editor.image_tools.button.hide()
    if hasattr(editor, "guide_tools"):
        editor.guide_tools.button.hide()
    editor.resize(1400, 900)
    editor.show()
    hashes = {}

    def capture(stage):
        editor.volume.calculate()
        app.processEvents()
        widgets = {"window": editor, **editor.views}
        for name, widget in widgets.items():
            image = widget.grab().toImage()
            hashes[stage + "/" + name] = hashlib.sha256(bytes(image.constBits())).hexdigest()

    capture("initial")
    editor.toggle("Rail", "Top", True)
    editor.select(("Top", "Rail", 2))
    capture("rail")
    editor.add_slice_at(614)
    capture("insert")
    editor.travel(False)
    capture("undo")
    g = editor.ghost
    g.load(Path(__file__).resolve().parent / "examples/NFB-v4.s3dx")
    g.move("Top", 36 + 8j)
    g.preview_angle(1.5)
    g.finish_angle(True)
    capture("ghost")
    editor.scan(712)
    capture("scan")
    editor.stop_scan()
    editor.views["Side"].zoom = 1.2
    editor.overlay.setChecked(True)
    capture("overlay")
    editor.close()
    return hashes


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(frames(Path(sys.argv[2]))))
        return
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python compare_views.py PATH_TO_V063")

    def run(root):
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="1")
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-E", __file__, "--worker", str(root)], env=env
            )
        )

    old = run(Path(sys.argv[1]).resolve())
    new = run(Path(__file__).resolve().parent)
    changed = [k for k in old.keys() | new.keys() if old.get(k) != new.get(k)]
    if changed:
        raise SystemExit(f"Different renders: {sorted(changed)}")
    print(len(old), "matching renders")


if __name__ == "__main__":
    main()
