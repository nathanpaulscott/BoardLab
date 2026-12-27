"""Run numerical fits off the GUI thread, keeping each edit atomic."""

from PySide6.QtCore import QEventLoop, Qt, QThread, QTimer
from PySide6.QtWidgets import QApplication


class FitThread(QThread):
    def __init__(self, work):
        super().__init__()
        self.work = work
        self.error = None

    def run(self):
        try:
            self.work()
        except Exception as exc:
            self.error = exc


def run_fit(window, work):
    """Allow painting during a fit but serialize input, history and file commands."""
    thread = FitThread(work)
    loop = QEventLoop()
    thread.finished.connect(loop.quit)
    previous = window.summary.text()
    timer = QTimer(window)
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: window.summary.setText("Recalculating interpolation…"))
    timer.start(120)
    QApplication.setOverrideCursor(Qt.BusyCursor)
    try:
        thread.start()
        loop.exec(QEventLoop.ExcludeUserInputEvents)
        thread.wait()
    finally:
        timer.stop()
        timer.deleteLater()
        window.summary.setText(previous)
        QApplication.restoreOverrideCursor()
    if thread.error is not None:
        raise thread.error
