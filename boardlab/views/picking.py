"""Screen-space hit tests against the last rendered frame."""

from PySide6.QtCore import QLineF

from boardlab.model.entities import SECTION


def ghost_hit(canvas, pos):
    """Use a small screen tolerance on the rendered line, never its interior."""
    ghost = canvas.e.ghost
    if not ghost.visible or canvas.view == SECTION:
        return False
    return any(path.contains(pos) for path in canvas.ghost_paths)


def nearby(canvas, pos):
    # Screen-space tolerance stays constant as the view zooms.
    """Return nearby (key, part, pixel position) hits ordered by pointer distance."""
    hits = [h for h in canvas.hits if QLineF(pos, h[2]).length() < 9]
    # Offer a collapsed handle even on the first click, before the anchor
    # is selected. A missing end handle and passive handles are excluded by at().
    visible = {(key, part) for key, part, _ in canvas.hits}
    for key, part, anchor in tuple(hits):
        if part != "anchor":
            continue
        points, i = canvas.e.board.chain(*key)
        for side in ("incoming", "outgoing"):
            if (key, side) in visible:
                continue
            z = points[i].at(side)
            if z is None:
                continue
            p = canvas.screen(z)
            if QLineF(p, anchor).length() <= 4 and QLineF(pos, p).length() < 9:
                hits.append((key, side, p))
    return sorted(hits, key=lambda h: QLineF(pos, h[2]).length())


def hit(canvas, pos):
    """Return the nearest selectable part or None over empty space."""
    return next(iter(canvas.nearby(pos)), None)
