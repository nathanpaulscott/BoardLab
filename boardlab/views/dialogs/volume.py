"""Read-only volume display. Both views use the same integrated sections."""

from math import ceil, floor, isfinite, log10

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QWidget


class VolumeButton(QPushButton):
    """Combine rapid edits into one calculation after the last committed change."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.dialog = QDialog(editor)
        self.dialog.setWindowTitle("Volume distribution")
        self.dialog.resize(860, 480)
        layout = QVBoxLayout(self.dialog)
        layout.setContentsMargins(20, 16, 20, 16)
        self.summary = QLabel()
        self.summary.setObjectName("brand")
        layout.addWidget(self.summary)
        self.chart = VolumeProfile()
        layout.addWidget(self.chart, 1)
        layout.addWidget(self.chart.detail)
        self.timer = QTimer(self, singleShot=True, interval=120)
        self.timer.timeout.connect(self.calculate)
        self.clicked.connect(self.open_chart)
        self.setStyleSheet("QPushButton {color:#63e7d1;font-weight:600}")
        self.setToolTip("Show volume distribution from tail to nose")

    def schedule(self):
        """Wait until a burst of key presses or a document rebuild settles."""
        self.timer.start()

    def calculate(self):
        """Read the current board without changing its geometry or undo history."""
        self.timer.stop()
        try:
            d = self.editor.board.dimensions()
            if not all(isfinite(v) and v >= 0 for v in d.volume_bins):
                raise ValueError("Check the board for inverted sections.")
        except (ValueError, ArithmeticError) as exc:
            self.setText("Volume unavailable…")
            self.summary.setText("Volume unavailable")
            self.chart.set_data((), (), str(exc))
            return
        self.setText(f"Volume  {d.litres:.2f} L…")
        bars = tuple(v / 1_000_000 for v in d.volume_bins)
        tail = sum(bars[: len(bars) // 2])
        self.summary.setText(
            f"{d.litres:.2f} L total     ·     Tail half  {tail:.2f} L"
            f"     ·     Nose half  {d.litres - tail:.2f} L"
        )
        self.chart.set_data(
            bars,
            d.quarter_litres,
            "Projected length from tail to nose     ·     240 equal intervals",
        )

    def open_chart(self):
        """Raise one modeless window so the board remains editable."""
        if self.timer.isActive():
            self.calculate()
        self.dialog.showNormal()
        self.dialog.raise_()
        self.dialog.activateWindow()


class VolumeProfile(QWidget):
    """Litres per equal-length interval, with a zero baseline and projected X axis."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(600, 300)
        self.detail = QLabel()
        self.bars = ()
        self.quarters = ()

    def set_data(self, bars, quarters, hint):
        """Replace the read-only profile and quarter summaries."""
        self.bars, self.quarters = bars, quarters
        self.detail.setText(hint)
        self.update()

    def plot(self):
        """Reserve space above the curve for the four quarter summaries."""
        return QRectF(self.rect()).adjusted(55, 91, -26, -36)

    def paintEvent(self, event):
        """Draw an unfilled line through the interval centres in quarter colours."""
        if not self.bars:
            return
        r = self.plot()
        peak = max(self.bars) or 1
        step = 10 ** (floor(log10(peak)) - 1)
        limit = 5 * step * ceil(peak / (5 * step))
        with QPainter(self) as p:
            p.setPen(QColor("#bdd6e3"))
            p.drawText(0, 77, "Litres per interval")
            for j, name in enumerate(("Tail", "25%", "50%", "75%", "Nose")):
                x = r.left() + j * r.width() / 4
                p.drawText(QRectF(x - 26, r.bottom() + 7, 52, 22), Qt.AlignCenter, name)
            for j in range(6):
                y = r.bottom() - j * r.height() / 5
                p.setPen(QColor("#345065"))
                p.drawLine(int(r.left()), round(y), int(r.right()), round(y))
                p.setPen(QColor("#bdd6e3"))
                p.drawText(
                    QRectF(0, y - 11, 47, 22), Qt.AlignRight | Qt.AlignVCenter, f"{limit * j / 5:g}"
                )
            profile = fitted_profile(self.bars, r, limit)
            p.setRenderHint(QPainter.Antialiasing)
            colors = ("#50dfbe", "#57cedd", "#81baff", "#b2a1fc")
            total = sum(self.quarters)
            quarter_width = r.width() / 4
            for q, volume in enumerate(self.quarters):
                x = r.left() + q * quarter_width
                color = QColor(colors[q])
                share = volume / total if total else 0
                p.save()
                p.setPen(color)
                font = p.font()
                font.setBold(True)
                font.setPixelSize(16)
                p.setFont(font)
                p.drawText(QRectF(x, 5, quarter_width, 23), Qt.AlignCenter, f"{volume:.2f} L")
                font.setPixelSize(14)
                font.setBold(False)
                p.setFont(font)
                p.drawText(QRectF(x, 29, quarter_width, 22), Qt.AlignCenter, f"{share:.1%}")
                p.setClipRect(QRectF(x, r.top() - 2, quarter_width, r.height() + 2))
                p.strokePath(profile, QPen(color, 2.5))
                p.restore()
                if q:
                    p.setPen(QPen(QColor("#b2c9db"), 1, Qt.DashLine))
                    p.drawLine(round(x), int(r.top()), round(x), int(r.bottom()))


def fitted_profile(values, rect, limit):
    """Shape-preserving cubic Hermite fit through equally spaced interval centres.

    Use the harmonic mean of adjacent slopes and flatten at extrema. This keeps
    the curve within each pair of sample values. Extend end values by half a
    bin so the fitted profile spans the plot without assuming zero end volume.
    """
    width = rect.width() / len(values)
    ys = [rect.bottom() - v * rect.height() / limit for v in values]
    delta = [b - a for a, b in zip(ys, ys[1:])]
    slopes = [0.0]
    for a, b in zip(delta, delta[1:]):
        slopes.append(2 * a * b / (a + b) if a * b > 0 else 0.0)
    slopes.append(0.0)
    path = QPainterPath()
    path.moveTo(rect.left(), ys[0])
    path.lineTo(rect.left() + width / 2, ys[0])
    for i in range(len(delta)):
        x = rect.left() + (i + 0.5) * width
        path.cubicTo(
            x + width / 3,
            ys[i] + slopes[i] / 3,
            x + 2 * width / 3,
            ys[i + 1] - slopes[i + 1] / 3,
            x + width,
            ys[i + 1],
        )
    path.lineTo(rect.right(), ys[-1])
    return path
