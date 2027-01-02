"""Read-only geometry checks for a newly opened board."""

from itertools import pairwise


def geometry_warnings(board):
    """Describe suspicious spacing and handle directions using one-based indices."""
    warnings = []
    close_stations = set()
    for i, (a, b) in enumerate(pairwise(board.slices), 1):
        gap = b.x - a.x
        if gap < 0.1:
            close_stations.add((a.x, b.x))
            warnings.append(f"Slices {i} and {i + 1} are {gap:.6g} mm apart.")

    # Features often converge at the tail and nose by design.
    for a, b in pairwise(board.names):
        indices = [
            str(i)
            for i, s in enumerate(board.slices[1:-1], 2)
            if s.points[a].p == s.points[b].p
        ]
        if indices:
            label = "slice" if len(indices) == 1 else "slices"
            warnings.append(f"{a} and {b} coincide on {label} {', '.join(indices)}.")

    for name, family in board.longitudinal.items():
        for view, projection in family.projections.items():
            label = f"{view} {name}"
            for i, (a, b) in enumerate(pairwise(projection.curve), 1):
                xs = a.p.real, b.p.real
                # A close station pair may appear on every slice-driven curve.
                if xs not in close_stations and xs[1] - xs[0] < 0.1:
                    warnings.append(
                        f"{label} points {i} and {i + 1} are {xs[1] - xs[0]:.6g} mm apart in X."
                    )
                if (a.segment("outgoing") or 0j).real < 0:
                    warnings.append(f"{label} point {i} has a left-facing outgoing handle.")
                if (b.segment("incoming") or 0j).real > 0:
                    warnings.append(f"{label} point {i + 1} has a right-facing incoming handle.")
    return warnings
