"""Display conversions only. All physical inputs and outputs are mm.

Units formats and parses distances after any ruler conversion. Shape3D's file units are
handled independently in exchange.py.
"""

import re
from dataclasses import dataclass
from math import ceil, floor, gcd, isfinite, log2, log10

NAMES = ("Millimetres", "Centimetres", "Decimal inches", "Fractional inches")
DENOMINATORS = (8, 16, 32, 64, 128, 256)


@dataclass(frozen=True)
class Units:
    """Immutable display settings shared by coordinate fields, grids and readouts.

    kind indexes NAMES. denominator sets the rounding increment for fractional inches.
    Formatting may lose precision, so retain original model values until the user
    enters a different reading.
    """

    kind: int = 0
    denominator: int = 64

    @property
    def factor(self) -> float:
        """Return millimetres per selected display unit."""
        return (1.0, 10.0, 25.4, 25.4)[self.kind]

    @property
    def symbol(self) -> str:
        """Return the unit suffix for labels, shared by both inch formats."""
        return ("mm", "cm", "in", "in")[self.kind]

    def show(self, mm: float, compact: bool = False) -> str:
        """Format mm as a decimal or reduced mixed fraction without a unit suffix."""
        x = mm / self.factor
        if self.kind != 3:
            digits = (3, 4, 5)[self.kind]
            s = f"{x:.{digits}f}"
            if float(s) == 0:
                s = s.lstrip("-")
            return s.rstrip("0").rstrip(".") if compact else s
        ticks = floor(abs(x) * self.denominator + 0.5)
        sign = "-" if x < 0 and ticks else ""
        return sign + self._mixed_inches(ticks)

    def _mixed_inches(self, ticks: int) -> str:
        """Reduce fractional-inch ticks to a whole number or mixed fraction."""
        n = self.denominator
        whole, part = divmod(ticks, n)
        if not part:
            return str(whole)
        g = gcd(part, n)
        return (f"{whole} " if whole else "") + f"{part // g}/{n // g}"

    def board_length(self, mm: float) -> str:
        """Round the full length before splitting so 12 inches carries to a foot."""
        return f"{self.show(mm, True)} {self.symbol} ({self.feet_inches(mm)})"

    def feet_inches(self, mm: float) -> str:
        """Format the secondary board length using the selected inch precision."""
        ticks = floor(mm / 25.4 * self.denominator + 0.5)
        feet, rest = divmod(ticks, 12 * self.denominator)
        return f"{feet}′ {self._mixed_inches(rest)}″"

    def read_length(self, text: str) -> float:
        """Accept the active unit or an explicit feet/inches board length."""
        s = text.strip().replace("′", "'").replace("″", '"')
        if "'" in s:
            feet, rest = s.split("'", 1)
            if not feet.strip().isdigit() or rest.strip().startswith("-"):
                raise ValueError("Use feet followed by inches")
            inches = Units(2).read(rest) if rest.strip() else 0
            if not 0 <= inches < 304.8:
                raise ValueError("Inches must be less than 12")
            return int(feet) * 304.8 + inches
        if s.endswith('"'):
            return Units(2).read(s)
        return self.read(s)

    def read(self, text: str) -> float:
        """Parse a display value into mm, accepting mixed fractions in inch modes.

        Reject malformed fractions, non-finite values and magnitudes over one million
        mm with ValueError.
        """
        s = text.strip().replace("−", "-").rstrip('"″').strip()
        if self.kind >= 2 and "/" in s:
            match = re.fullmatch(r"([+-]?)(?:(\d+)(?:\s+|-))?(\d+)\s*/\s*(\d+)", s)
            if not match:
                raise ValueError("Use 7 1/2 or 7.5")
            sign, whole, num, den = match.groups()
            if not int(den):
                raise ValueError("Zero denominator")
            try:
                x = (-1 if sign == "-" else 1) * (int(whole or 0) + int(num) / int(den))
            except OverflowError:
                raise ValueError("Out of range") from None
        else:
            x = float(s)
        mm = x * self.factor
        if not isfinite(mm) or abs(mm) > 1e6:
            raise ValueError("Out of range")
        return mm

    def grid(self, scale: float) -> float:
        """Choose grid spacing in mm for a scale expressed in pixels per mm.

        Use binary divisions for fractional inches and a decimal 1, 2, 5 progression
        otherwise.
        """
        gap = (83 if self.kind == 3 else 57) / (scale * self.factor)
        if self.kind == 3:
            return max(1 / self.denominator, 2 ** ceil(log2(gap))) * self.factor
        base = 10 ** floor(log10(gap))
        return next(m * base for m in (1, 2, 5, 10) if m * base >= gap) * self.factor
