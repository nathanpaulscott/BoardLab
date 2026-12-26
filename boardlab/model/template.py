"""The five-slice demonstration design, independent of the XML reader."""

from math import isfinite

from boardlab.model.bezier import LongitudinalPoint, Point, value
from boardlab.model.entities import APEX, BASE, CORE, DECK, SIDE, TOP


def initialise(board, length=1950.0):
    """Build the example board, scaling template X coordinates to length in mm."""
    if not isfinite(length) or length < 1:
        raise ValueError("Invalid length")
    board.length = length
    board.configure(CORE)
    k = length / 1950

    def projection(name, view, coords):
        """Convert seven absolute controls into two cubics sharing a middle knot."""
        p, q, r, s, t, u, v = [complex(x * k, y) for x, y in coords]
        v = complex(length, v.imag)
        board.longitudinal[name].define(
            view,
            [
                LongitudinalPoint(p, None, q - p),
                LongitudinalPoint(s, r - s, t - s, "Horizontal"),
                LongitudinalPoint(v, u - v),
            ],
            editable=True,
        )

    projection(
        APEX,
        TOP,
        [
            (0, 38),
            (12, 155),
            (470, 260),
            (950, 260),
            (1500, 260),
            (1930, 120),
            (1950, 10),
        ],
    )
    projection(
        DECK,
        SIDE,
        [
            (0, 69),
            (260, 64),
            (580, 63),
            (930, 63),
            (1350, 63),
            (1730, 81),
            (1950, 147),
        ],
    )
    projection(
        BASE,
        SIDE,
        [
            (0, 55),
            (260, 10),
            (580, 0),
            (930, 0),
            (1350, 0),
            (1730, 34),
            (1950, 138),
        ],
    )
    board.slices = []
    for j in range(5):
        x = j * length / 4
        w, h, b = [
            value(board.curve(n, v), x) for n, v in [(APEX, TOP), (DECK, SIDE), (BASE, SIDE)]
        ]
        z = h - b

        def pt(y, f, inc, out, mode="Continuous"):
            """Construct a template section point using the local section dimensions."""

            def vec(pair):
                """Map a template handle into the section plane."""
                return None if pair is None else complex(pair[0] * w, pair[1] * z)

            a = Point(complex(y * w, b + f * z), vec(inc), vec(out), mode)
            if mode == "Vertical":
                a.direction = -1j
            return a

        board.slices.append(
            board.make_slice(
                x,
                dict(
                    zip(
                        board.names,
                        [
                            pt(0, 1, None, (0.29, 0), "Horizontal"),
                            pt(0.73, 0.83, (-0.15, 0.106), (0.15, -0.106)),
                            pt(1, 0.38, (0, 0.15), (0, -0.17), "Vertical"),
                            pt(0.91, 0.07, (0.05, 0.05), (-0.07, -0.07)),
                            pt(0, 0, (0.37, 0), None, "Horizontal"),
                        ],
                    )
                ),
            )
        )

    for name in board.names:
        for view in (TOP, SIDE):
            board.refresh_locked(name, view)
