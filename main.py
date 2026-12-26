"""Desktop entry point. Run python main.py from the release directory."""

import sys

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from boardlab.views.main_window import Editor


def main() -> None:
    app = QApplication(sys.argv)
    editor = Editor(QSettings("BoardLab", "BoardLab"))
    editor.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
