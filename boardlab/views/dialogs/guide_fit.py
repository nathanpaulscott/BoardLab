"""Fit controls and asynchronous solver bridge for the measurements window."""

from threading import Event

from PySide6.QtCore import QObject, QRunnable, QSignalBlocker, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QProgressBar,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from boardlab.model.curve_fitting import FitOptions, residuals, smoothing_weight, solve, statistics
from boardlab.model.entities import SECTION
from boardlab.model.guides import BOTH, LOWER, plane
from boardlab.views.widgets import button, label


class FitResult(QObject):
    """Keep the signal alive independently of the window receiving it."""

    finished = Signal(int, object)


class FitJob(QRunnable):
    """Solve on the detached board. Only the GUI thread may present the result."""

    def __init__(self, board, options, revision):
        super().__init__()
        self.board, self.options, self.revision = board, options, revision
        self.cancelled = Event()
        self.result = FitResult()

    def run(self):
        try:
            result = solve(self.board, self.options, cancelled=self.cancelled.is_set)
        except Exception as exc:
            result = exc
        if not self.cancelled.is_set():
            self.result.finished.emit(self.revision, result)


class FitPanel(QWidget):
    def __init__(self, d):
        super().__init__()
        self.d = d
        self.controller = d.editor.app.fitting
        self.job = None
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(label("Smoothness α"), 0, 0, Qt.AlignTop)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 100)
        self.weight = QDoubleSpinBox()
        self.weight.setDecimals(2)
        self.weight.setKeyboardTracking(False)
        self.slider.setToolTip(
            "Zero fits the measurements alone. Increase to reduce changes in curvature."
        )
        self.weight.setRange(0, 1)
        self.weight.setSingleStep(0.01)
        self.weight.setValue(0.5)
        self.slider.setValue(50)
        self.slider.valueChanged.connect(lambda n: self.weight.setValue(n / 100))
        self.weight.valueChanged.connect(self.sync)
        scale = QVBoxLayout()
        scale.setSpacing(0)
        scale.addWidget(self.slider)
        ends = QHBoxLayout()
        ends.addWidget(label("Accuracy", "heading"))
        ends.addStretch()
        ends.addWidget(label("Smoothness", "heading"))
        scale.addLayout(ends)
        grid.addLayout(scale, 0, 1)
        grid.setColumnStretch(1, 1)
        self.slider.setAccessibleName("Smoothness")
        self.weight.setAccessibleName("Smoothness alpha")
        grid.addWidget(self.weight, 0, 2, Qt.AlignTop)
        self.stats = label("")
        self.stats.setWordWrap(True)
        grid.addWidget(self.stats, 1, 0, 1, 3)
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Calculating preview fit")
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(self.stats.sizeHint().height())
        self.progress.hide()
        grid.addWidget(self.progress, 1, 0, 1, 3)
        self.preview = button("Preview fit", self.start)
        self.apply_button = button("Apply fit", self.apply)
        self.cancel = button("Cancel preview", d.invalidate)
        actions = QHBoxLayout()
        grid.addLayout(actions, 2, 0, 1, 3)
        for w in (self.preview, self.apply_button, self.cancel):
            actions.addWidget(w, 1)

    @property
    def busy(self):
        return self.job is not None

    def sync(self, value):
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(100 * value))
        self.d.invalidate()

    def options(self):
        d = self.d
        surface = BOTH if plane(d.key) == SECTION and d.both.isChecked() else d.key
        return FitOptions(
            surface, d.target.currentText(), d.editor.station, smoothing_weight(self.weight.value())
        )

    def refresh(self):
        """Report residuals in measurement order. The table owns the display order."""
        d = self.d
        opt = self.options()
        candidate = self.controller.preview
        self.apply_button.setEnabled(candidate is not None and not self.busy)
        self.cancel.setEnabled(candidate is not None or self.busy)
        self.preview.setEnabled(False)
        missing = opt.anchor_error(d.editor.board)
        self.stats.setText(missing)
        if not d.guides.points(d.key):
            return []
        try:
            # Keep row errors available while entering the other surface's anchors.
            if missing and opt.surface == BOTH:
                opt = FitOptions(d.key, "", opt.station)
            errors = residuals(d.editor.board, opt)
            rms, peak = statistics(errors)
            message = f"RMS {rms:.3f}   Max {peak:.3f} mm"
            if candidate is not None:
                errors = residuals(candidate, opt, reference=d.editor.board)
                rms, peak = statistics(errors)
                message += f"   →   RMS {rms:.3f}   Max {peak:.3f} mm"
            self.stats.setText(missing or message)
            self.preview.setEnabled(not self.busy and not missing)
            if opt.surface == BOTH and d.key == LOWER and d.guides.shared() is not None:
                # Fit both counts the common row once, but both tables display its error.
                lower = FitOptions(LOWER, "", opt.station)
                rows = residuals(candidate or d.editor.board, lower, reference=d.editor.board)
                return abs(rows[LOWER])
            return abs(errors[d.key]) if opt.view == SECTION else errors[d.key]
        except (ValueError, KeyError) as ex:
            self.stats.setText(str(ex))
            return []

    def _set_job(self, job):
        """Pair each accepted job with one cursor push and one restoration."""
        self.job = job
        if self.busy:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.preview.setEnabled(False)
            self.apply_button.setEnabled(False)
            self.cancel.setEnabled(True)
            self.d.table.notice.stop()
            self.d.status.setText("Calculating the fit on a temporary copy…")
        else:
            QApplication.restoreOverrideCursor()
        self.d.set_fitting(self.busy)
        self.slider.setEnabled(not self.busy)
        self.weight.setEnabled(not self.busy)
        self.stats.setVisible(not self.busy)
        self.progress.setVisible(self.busy)

    def discard(self):
        """Invalidate even a result already queued for delivery to the GUI."""
        self.controller.cancel()
        if self.busy:
            self.job.cancelled.set()
            self._set_job(None)

    def start(self):
        if self.busy:
            return
        d = self.d
        d.editor.cancel()
        try:
            options = self.options()
            revision, board = self.controller.start(options)
            job = FitJob(board, options, revision)
            job.result.finished.connect(self.complete, Qt.QueuedConnection)
            self._set_job(job)
            d.repaint_views()
            QThreadPool.globalInstance().start(job)
        except Exception as exc:
            self.discard()
            d.refresh()
            d.status.setText(str(exc) or type(exc).__name__)

    @Slot(int, object)
    def complete(self, revision, result):
        # A cancelled job can finish after another preview has already begun.
        if not self.busy or self.job.revision != revision:
            return
        self._set_job(None)
        current = revision == self.controller.revision
        if current:
            if isinstance(result, Exception):
                self.controller.cancel()
                message = str(result) or type(result).__name__
            else:
                candidate, converged = result
                self.controller.receive(revision, candidate)
                message = (
                    "Pink shows the proposed fit. Apply commits one board edit."
                    if converged
                    else "Iteration limit reached. Check the pink preview before applying."
                )
        self.d.refresh()
        if current:
            self.d.status.setText(message)

    def apply(self):
        if not self.busy and self.controller.preview is not None:
            self.controller.apply()
            self.d.status.setText("Fit applied. Ctrl+Z restores the previous board.")
