"""Draw a reference without creating editable hits."""

from PySide6.QtGui import QColor

from boardlab.model.entities import SECTION, SIDE, TOP


def draw_ghost(editor, view, trace):
    """Draw behind the design and return only pickable screen paths."""
    ghost = editor.ghost
    if not ghost.visible:
        return []
    colour = QColor(ghost.colour)
    colour.setAlphaF(ghost.opacity / 100)
    width = ghost.width + (0.6 if ghost.selected == view else 0)
    x, y, z = ghost.xyz
    b = ghost.display_board
    if view == SECTION:
        e = editor
        station = e.preview if e.preview is not None else e.board.slices[e.station]
        section = ghost.section(station.x * e.scale_preview)
        if section is not None:
            points = section if ghost.skin else [section.points[n] for n in b.names]
            for mirror in (False, True):
                trace(
                    points,
                    colour,
                    1,
                    mirror,
                    local=width,
                    shift=complex(y, z),
                    segments=ghost.skin is not None,
                    scale=ghost.preview_ratio,
                )
        return []
    shift = complex(x, y if view == TOP else z)
    paths = []
    for name in b.names:
        if (view, name) in ghost.hidden or b.projection(name, view) is None:
            continue
        if view == SIDE:
            curve = (ghost.preview or ghost.pitch).side[name]
        else:
            curve = ghost.skin.top[name] if ghost.skin else b.curve(name, TOP)
        for mirror in (False, True) if view == TOP else (False,):
            paths.append(
                trace(curve, colour, 1, mirror, local=width, shift=shift, scale=ghost.preview_ratio)
            )
    return paths
