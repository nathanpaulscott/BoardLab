"""Context menus and the overlap chooser."""

from PySide6.QtCore import QLineF, Qt
from PySide6.QtGui import QActionGroup, QColor, QIcon, QPixmap
from PySide6.QtWidgets import QMenu

from boardlab.model.bezier import value
from boardlab.model.entities import EPS, SECTION, TOP
from boardlab.views.palette import AXES, INK, PARTS


def insertion_actions(canvas, menu, pos):
    """Populate insertion commands using the view and position of the click."""
    e = canvas.e
    b = e.board
    v = canvas.view
    q = canvas.world(pos)
    u = e.prefs.units

    def heading(text):
        menu.addAction(text).setEnabled(False)

    def option(text, data, fn):
        action = menu.addAction(text.replace("&", "&&"))
        action.setData(data)
        action.triggered.connect(lambda checked=False: fn())

    if v == SECTION:
        y = abs(q.real)
        heading(f"Add control point    /    Y {u.show(y, True)} {u.symbol}")
        choices = b.section_options(e.station, y, q.imag)
        for surface, after, t, z in choices:
            option(
                f"{surface}    ·    after {after}\tZ {u.show(z, True)}",
                ("family", after, t),
                lambda n=after, f=t: e.name_family(n, f),
            )
        if not choices:
            heading("Choose Y inside a section segment")
        return
    x = q.real
    tol = max(EPS, 0.51 / canvas.scales()[0])
    # Snap the clicked pixel to an existing design station when possible.
    station = min(b.slices, key=lambda s: abs(s.x - x))
    if abs(station.x - x) <= tol:
        x = station.x
    else:
        near = [
            p.p.real
            for n in b.names
            if (v, n) not in e.hidden
            for p in (b.longitudinal[n].active(v) or [])
            if abs(p.p.real - x) <= tol
        ]
        if near:
            x = min(near, key=lambda px: abs(px - x))
    if not 0 <= x <= b.length:
        heading("Choose X between tail and nose")
        return
    heading(f"{v}    /    X {u.show(e.display_x(x), True)} {u.symbol}")
    if abs(station.x - x) > tol:
        option("Add slice", ("slice", x), lambda: e.add_slice_at(x))
    else:
        heading("Slice already here")
    target = abs(q.imag) if v == TOP else q.imag
    eligible = []
    for n in b.names:
        guide = b.longitudinal[n].active(v)
        if (v, n) in e.hidden or not guide or any(abs(a.p.real - x) <= tol for a in guide):
            continue
        height = value(guide, x)
        eligible.append((abs(height - target), n, height))
    if eligible:
        menu.addSeparator()
        heading("Add control point    /    nearest first")
        for _, n, h in sorted(eligible):
            option(
                f"{n}\t{AXES[v][1]} {u.show(h, True)}",
                ("guide", n, x),
                lambda name=n: e.add_guide_at(v, name, x),
            )
    else:
        heading("No available guide at this X")


def tangent_actions(canvas, menu, pos, hits):
    """Offer tangent ownership actions on editable and locked projections."""
    view, editor = canvas.view, canvas.e
    if view == SECTION:
        return
    board = editor.board
    world = canvas.world(pos)
    x = min(board.length, max(0, world.real))
    for name in board.names:
        if (view, name) in editor.hidden or not board.can_toggle(name, view):
            continue
        projection = board.projection(name, view)
        touched = any(key[1] == name for key, _, _ in hits) or any(
            QLineF(pos, canvas.screen(point.p)).length() < 9 for point in projection.curve
        )
        y = value(projection.curve, x)
        if view == TOP and world.imag < 0:
            y = -y
        if not touched and QLineF(pos, canvas.screen(complex(x, y))).length() >= 9:
            continue
        menu.addSeparator()
        group = QActionGroup(menu)
        for key, title, automatic in (
            ("auto", "Reset curve tangents to automatic", True),
            ("manual", "Set curve tangents to manual", False),
        ):
            action = menu.addAction(f"{title}   ·   {name}".replace("&", "&&"))
            group.addAction(action)
            action.setData((key, view, name))
            action.setCheckable(True)
            action.setChecked(projection.tangent_auto == automatic)
            # Reset is useful even when the curve already has automatic tangents.
            action.setEnabled(automatic or projection.tangent_auto)
            action.triggered.connect(
                lambda checked=False, n=name, auto=automatic: editor.set_tangent_ownership(
                    view, n, auto
                )
            )


def choose_point(canvas, pos, hits, numeric):
    """Let the user disambiguate overlapping parts before editing or entering values."""
    menu = QMenu(canvas)
    menu.setStyleSheet("""
        QMenu {background:#172c3d;color:#e5f1f8;border:1px solid #537388;padding:5px;}
        QMenu::item {padding:7px 18px 7px 29px;border-radius:3px;}
        QMenu::item:selected {background:#315972;color:white;}
        QMenu::item:disabled {color:#82e1d3;font-weight:bold;}
        QMenu::separator {height:1px;background:#37536a;margin:4px;}
    """)
    e = canvas.e
    if numeric:
        if canvas.view == SECTION:
            menu.addAction("Copy rail profile\tCtrl+C", e.copy_profile)
            paste = menu.addAction("Paste rail profile\tCtrl+V", e.paste_profile)
            paste.setEnabled(e.profile is not None)
            menu.addSeparator()
        canvas.insertion_actions(menu, pos)
        canvas.tangent_actions(menu, pos, hits)
        board = e.board
        if canvas.view == SECTION:
            stations = [e.station]
        else:
            distances = sorted(
                (abs(canvas.screen(s.x).x() - pos.x()), i) for i, s in enumerate(board.slices)
            )
            stations = [i for distance, i in distances if distance <= 6]
        eligible = [i for i in stations if board.can_remove_slice(i)]
        if eligible:
            menu.addSeparator()
            for i in eligible:
                x = e.prefs.units.show(e.display_x(board.slices[i].x), True)
                action = menu.addAction(
                    f"Remove slice {i + 1}    ·    X {x} {e.prefs.units.symbol}"
                )
                action.setData(("remove_slice", i))
                action.triggered.connect(lambda checked=False, index=i: e.remove_slice_at(index))
        removable = [key for key, part, _ in hits if part == "anchor" and e.board.can_remove(*key)]
        if removable:
            menu.addSeparator()
            for key in removable:
                v, n, index = key
                where = "all slices" if v == SECTION else f"point {index + 1}"
                action = menu.addAction(
                    f"Remove control point   ·   {n}   ·   {where}".replace("&", "&&")
                )
                action.setData(("remove", key))
                action.triggered.connect(lambda checked=False, k=key: e.remove_anchor(k))
    if hits:
        if numeric:
            menu.addSeparator()
        title = "Edit coordinates" if numeric else "Choose a point"
        menu.addAction(f"{title}    /    {canvas.view}    ·    {e.prefs.units.symbol}").setEnabled(
            False
        )
        menu.addSeparator()
    for key, part, _ in hits:
        view, name, index = key
        points, i = e.board.chain(*key)
        z = points[i].at(part)
        if z is None:
            continue
        if view == SECTION:
            place = e.board.slice_label(index)
        elif index == 0:
            place = "Tail"
        elif index == len(points) - 1:
            place = "Nose"
        else:
            place = f"Point {index + 1}"
        axes = AXES[view]
        coords = f"{axes[0]} {e.prefs.units.show(e.display_x(z.real, view), True)}    {axes[1]} {e.prefs.units.show(z.imag, True)}"
        locked = part == "anchor" and all(e.board.locks(*key))
        title = f"{name}   ·   {place}   ·   {part.title()}" + (" (locked)" if locked else "")
        icon = QPixmap(12, 12)
        icon.fill(QColor(e.color(name) if part == "anchor" else INK[PARTS.index(part)]))
        action = menu.addAction(QIcon(icon), title.replace("&", "&&") + "\t" + coords)
        action.setData((key, part))
        if (key, part) == (e.key, e.part):
            font = action.font()
            font.setBold(True)
            action.setFont(font)
        action.triggered.connect(lambda checked=False, k=key, t=part: canvas.pick(k, t, numeric))
    menu.aboutToHide.connect(menu.deleteLater)
    menu.popup(canvas.mapToGlobal(pos.toPoint()))


def pick(canvas, key, part, numeric):
    """Select a part and optionally transfer focus to its numeric field."""
    canvas.e.select(key, part)
    canvas.setFocus(Qt.MouseFocusReason)
    canvas.e.enter_view(canvas.view)
    if numeric:
        canvas.e.focus_field(part)
