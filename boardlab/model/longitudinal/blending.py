"""Fit one cubic per real span to proportional virtual cross-sections."""

import numpy as np

from boardlab.model.longitudinal.fitting import fit_handles
from boardlab.model.longitudinal.frame import Frame


def calculate(board, name, view, points):
    frame = Frame(board, name, view, points)
    # Even short intervals need enough observations to determine two arms.
    x = np.concatenate(
        [
            np.linspace(left, right, max(8, int(np.ceil((right - left) / 10))) + 1)[1:-1]
            for left, right in zip(frame.x, frame.x[1:])
        ]
    )
    fit_handles(frame, points, x, frame.linear(x))
