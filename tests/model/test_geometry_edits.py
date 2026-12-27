import unittest
from copy import deepcopy

from boardlab.model.bezier import cubic, value
from boardlab.model.board import Board
from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP
from boardlab.model.longitudinal.registry import calculate


def bez(a, b, t):
    p, q, r, s = cubic(a, b)
    return (1 - t) ** 3 * p + 3 * t * (1 - t) ** 2 * q + 3 * t * t * (1 - t) * r + t**3 * s


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.b = Board()

    def test_default(self):
        b = self.b
        self.assertEqual([s.x for s in b.slices], [0, 487.5, 975, 1462.5, 1950])
        self.assertEqual(b.names, [DECK, "Deck 1", APEX, "Rail", BASE])
        for n, v in ((APEX, TOP), (DECK, SIDE), (BASE, SIDE)):
            pts = b.curve(n, v)
            self.assertEqual(len(pts), 3)
            self.assertIsNone(pts[0].incoming)
            self.assertIsNone(pts[-1].outgoing)
            for s in b.slices:
                p = s.points[n].p
                self.assertAlmostEqual(p.real if v == TOP else p.imag, value(pts, s.x))

    def test_locks(self):
        for s in range(5):
            for n in self.b.names:
                a = self.b.slices[s].points[n]
                old = a.p
                self.b.change((SECTION, n, s), "anchor", 33 + 44j)
                self.assertEqual(
                    a.p,
                    old if n in (DECK, BASE) else complex(old.real if n == APEX else 33, 44),
                )

    def test_guide_to_slice(self):
        b = self.b
        for n, v in ((APEX, TOP), (DECK, SIDE), (BASE, SIDE)):
            old = [s.points[n].p for s in b.slices]
            b.change((v, n, 1), "anchor", 811 + 100j)
            for s, p in zip(b.slices, old):
                c = value(b.curve(n, v), s.x)
                self.assertEqual(
                    s.points[n].p,
                    complex(c, p.imag) if v == TOP else complex(p.real, c),
                )

    def test_apex_side_ownership(self):
        b = self.b
        with self.assertRaises(ValueError):
            b.set_projection_editable(APEX, TOP, False)
        original = deepcopy(b.curve(APEX, SIDE))
        outline = deepcopy(b.curve(APEX, TOP))
        b.set_projection_editable(APEX, SIDE, True)
        self.assertEqual(b.curve(APEX, SIDE), original)
        key = (SECTION, APEX, 2)
        a = b.slices[2].points[APEX]
        self.assertEqual(b.locks(*key), (True, True))
        old = a.p
        b.change(key, "anchor", old + 3 + 4j)
        self.assertEqual(a.p, old)
        b.change(key, "incoming", old + 9j)
        self.assertEqual(a.incoming, 9j)
        b.change((SIDE, APEX, 2), "anchor", original[2].p + 3j)
        self.assertAlmostEqual(a.p, old + 3j)
        b.change((SIDE, APEX, 2), "outgoing", original[2].p + 95 + 10j)
        b.insert_projection_knot(APEX, SIDE, 730)
        manual = deepcopy(b.curve(APEX, SIDE))
        b.change((SIDE, DECK, 1), "outgoing", 1270 + 86j)
        self.assertEqual(manual, b.curve(APEX, SIDE))
        self.assertEqual(outline, b.curve(APEX, TOP))
        slices = deepcopy(b.slices)
        b.set_projection_editable(APEX, SIDE, False)
        self.assertEqual(slices, b.slices)
        self.assertEqual(b.locks(*key), (True, False))
        self.assertIn(730, [pt.p.real for pt in b.curve(APEX, SIDE)])
        self.assertEqual(manual[3].outgoing, b.curve(APEX, SIDE)[3].outgoing)
        for name in (BASE, DECK):
            previous = deepcopy(b.curve(APEX, SIDE))
            b.change((SIDE, name, 1), "outgoing", 1300 + 43j)
            self.assertFalse(b.projection(APEX, SIDE).tangent_auto)
            self.assertEqual(previous, b.curve(APEX, SIDE))
        b.change(key, "anchor", old + 1j)
        self.assertEqual(a.p, old + 1j)
        auto = deepcopy(b.curve(APEX, SIDE))
        b.set_projection_editable(APEX, SIDE, True)
        self.assertEqual(auto, b.curve(APEX, SIDE))

    def test_ownership(self):
        b = self.b
        n = "Deck 1"
        old = deepcopy(b.slices)
        b.set_projection_editable(n, TOP, True)
        self.assertEqual(old, b.slices)
        pts = b.curve(n, TOP)
        self.assertEqual([a.p.real for a in pts], [s.x for s in old])
        b.change((TOP, n, 2), "anchor", 850 + 169j)
        b.remove_projection_knot(n, TOP, 1)
        for before, s in zip(old, b.slices):
            self.assertEqual(s.points[n].p.imag, before.points[n].p.imag)
            self.assertAlmostEqual(s.points[n].p.real, value(pts, s.x))
        self.assertNotEqual(b.slices[2].points[n].p.real, 169)
        b.set_projection_editable(n, SIDE, True)
        self.assertEqual(b.locks(SECTION, n, 1), (True, True))
        current = deepcopy(b.slices)
        b.set_projection_editable(n, TOP, False)
        self.assertEqual(current, b.slices)
        self.assertEqual(b.locks(SECTION, n, 1), (False, True))

    def test_family_split(self):
        b = self.b
        old = deepcopy(b.slices)
        b.insert_longitudinal_curve(APEX, "Channel")
        for s, o in zip(b.slices, old):
            for i in range(101):
                t = i / 100
                a, c = [APEX, "Channel"] if t < 0.5 else ["Channel", "Rail"]
                self.assertLess(
                    abs(
                        bez(o.points[APEX], o.points["Rail"], t)
                        - bez(s.points[a], s.points[c], 2 * t if t < 0.5 else 2 * t - 1)
                    ),
                    1e-9,
                )
        self.assertEqual(b.locks(SECTION, "Channel", 2), (False, False))
        with self.assertRaises(ValueError):
            b.insert_longitudinal_curve(BASE, "channel")

    def test_guide_split(self):
        b = self.b
        old = deepcopy(b.curve(APEX, TOP))
        b.insert_projection_knot(APEX, TOP, 567)
        for x in range(0, 1951, 10):
            self.assertAlmostEqual(value(old, x), value(b.curve(APEX, TOP), x), 8)
        with self.assertRaises(ValueError):
            b.remove_projection_knot(APEX, TOP, 0)

    def test_tangents(self):
        b = self.b
        k = (SECTION, "Deck 1", 2)
        a = b.slices[2].points[k[1]]

        def mode(m):
            b.change(k, "mode", m)

        def move():
            b.change(k, "outgoing", a.p + 10 - 13j)

        move()
        self.assertAlmostEqual((a.incoming / a.outgoing).imag, 0)
        mode("Angular")
        old = a.incoming
        b.change(k, "outgoing", a.p + 3j)
        self.assertEqual(a.incoming, old)
        mode("Vertical")
        move()
        self.assertEqual(a.outgoing.real, 0)
        mode("Horizontal")
        move()
        self.assertEqual(a.outgoing.imag, 0)
        mode("Continuous")
        move()
        mode("Fixed angle")
        d = a.direction
        b.change(k, "outgoing", a.p + 21)
        self.assertAlmostEqual((a.outgoing / d).imag, 0)
        mode("Passive")
        self.assertIsNone(a.at("outgoing"))
        mode("Continuous")
        self.assertTrue(a.outgoing)

    def test_toggle_keeps_authored_geometry(self):
        for n in ("Rail", "Deck 1"):
            for v in (TOP, SIDE):
                b = Board()
                b.set_projection_editable(n, v, True)
                b.remove_projection_knot(n, v, 1)
                b.change((v, n, 1), "anchor", 884 + 111j)
                b.insert_projection_knot(n, v, 1333)
                b.insert_projection_knot(n, v, 1610)
                b.change((v, n, 5), "incoming", 1850 + 110j)
                b.change((v, n, 4), "mode", "Fixed angle")
                b.change((v, n, 5), "mode", "Vertical" if v == TOP else "Horizontal")
                before = deepcopy(b.curve(n, v))
                slices = deepcopy(b.slices)
                for on in (False, True, False, True):
                    b.set_projection_editable(n, v, on)
                    self.assertEqual(b.curve(n, v), before)
                    self.assertEqual(b.slices, slices)
                    self.assertEqual(b.locks(SECTION, n, 2)[int(v == SIDE)], on)

    def test_reference_tangents(self):
        b = self.b

        def slope(v):
            return v.imag / v.real

        for n in ("Rail", "Deck 1"):
            for v in (TOP, SIDE):
                pts = b.curve(n, v)
                self.assertEqual([a.p for a in pts], b.samples(n, v))
                for i, part in [(0, "outgoing"), (-1, "incoming")]:
                    section = b.slices[i].points
                    if v == TOP:
                        ratio = section[n].p.real / section[APEX].p.real
                        expected = ratio * slope(getattr(b.curve(APEX, TOP)[i], part))
                    else:
                        z0 = section[BASE].p.imag
                        ratio = (section[n].p.imag - z0) / (section[DECK].p.imag - z0)
                        expected = sum(
                            w * slope(getattr(b.curve(f, SIDE)[i], part))
                            for f, w in [(BASE, 1 - ratio), (DECK, ratio)]
                        )
                    self.assertAlmostEqual(slope(getattr(pts[i], part)), expected)
        b.change((SECTION, "Rail", 4), "anchor", 0 + 138j)
        self.assertEqual(b.curve("Rail", TOP)[-1].incoming.imag, 0)
        self.assertAlmostEqual(
            slope(b.curve("Rail", SIDE)[-1].incoming),
            slope(b.curve(BASE, SIDE)[-1].incoming),
        )

    def test_automatic_and_manual(self):
        for n in ("Rail", "Deck 1"):
            for v, ref in ((TOP, APEX), (SIDE, BASE), (SIDE, DECK)):
                b = Board()
                b.set_projection_editable(n, v, True)
                b.change((v, n, 4), "incoming", 1900 + 75j)
                manual = deepcopy(b.curve(n, v))
                b.set_projection_editable(n, v, False)
                auto = deepcopy(b.curve(n, v))
                self.assertEqual(manual, auto)
                self.assertFalse(b.projection(n, v).tangent_auto)
                b.change((v, ref, 2), "incoming", 1913 + 121j)
                current = b.curve(n, v)
                self.assertEqual(current[-1], manual[-1])
                self.assertEqual(current, manual)
                b.set_projection_editable(n, v, True)
                self.assertEqual(b.curve(n, v)[-1], manual[-1])

    def test_off_station_slice_change(self):
        b = self.b
        b.set_projection_editable("Rail", TOP, True)
        b.change((TOP, "Rail", 2), "anchor", 850 + 219j)
        b.remove_projection_knot("Rail", TOP, 1)
        before = deepcopy(b.curve("Rail", TOP))
        b.set_projection_editable("Rail", TOP, False)
        old = b.slices[2].points["Rail"].p
        for d in (3, 5, 9, 0):
            b.change((SECTION, "Rail", 2), "anchor", old + d)
            pts = b.curve("Rail", TOP)
            self.assertEqual(pts, b.reference_projection("Rail", TOP))
            for s in b.slices:
                self.assertAlmostEqual(value(pts, s.x), s.points["Rail"].p.real)
        # Editing the station added a knot, and re-enabling must keep it.
        self.assertIn(850, [a.p.real for a in pts])
        self.assertGreater(len(pts), len(before))
        b.set_projection_editable("Rail", TOP, True)
        self.assertIs(b.curve("Rail", TOP), pts)

    def test_continuous_section(self):
        b = self.b
        b.insert_longitudinal_curve("Rail", "Channel")
        b.set_projection_editable("Rail", TOP, True)
        b.change((TOP, "Rail", 2), "anchor", 820 + 205j)
        b.change((SECTION, "Deck 1", 1), "incoming", 121 + 53j)
        before = deepcopy(b.slices)
        for s in b.slices:
            sample = b.section_at(s.x)
            self.assertEqual(sample, s)
            self.assertIsNot(sample.points["Rail"], s.points["Rail"])
            for delta in (-1e-6, 1e-6):
                adjacent = b.section_at(s.x + delta)
                for n, a in s.points.items():
                    for part in ("incoming", "anchor", "outgoing"):
                        z = a.at(part)
                        if z is not None:
                            self.assertLess(abs(adjacent.points[n].at(part) - z), 1e-3)
        for x in (0, 125, 639, 820, 1585, 1949.9):
            preview = b.section_at(x)
            for n, p in preview.points.items():
                self.assertAlmostEqual(
                    p.p.real, 0 if n in (DECK, BASE) else value(b.curve(n, TOP), x)
                )
                self.assertAlmostEqual(p.p.imag, value(b.curve(n, SIDE), x))
        self.assertEqual(b.slices, before)

    def test_scan_taper(self):
        b = self.b
        for x in (33.5, 725.1, 1411, 1940.3):
            p = b.section_at(x).points
            w = p[APEX].p.real
            h = (p[DECK].p - p[BASE].p).imag
            self.assertAlmostEqual(p[DECK].outgoing.real, 0.29 * w)
            self.assertAlmostEqual(p[APEX].incoming.imag, 0.15 * h)
            self.assertIsNone(p[DECK].incoming)
            self.assertIsNone(p[BASE].outgoing)

    def test_insert_irregular_stations(self):
        b = self.b
        b.insert_longitudinal_curve("Deck 1", "Flute")
        b.set_projection_editable("Rail", TOP, True)
        b.set_projection_editable("Deck 1", SIDE, True)
        b.change((SIDE, "Deck 1", 2), "outgoing", 1130 + 72j)
        b.set_projection_editable("Deck 1", SIDE, False)
        original = deepcopy(b)
        for x in (1488.5, 27.5, 1312.25, 1000):
            expected = b.section_at(x)
            i = b.insert_slice(x)
            self.assertEqual(expected, b.slices[i])
            self.assertEqual(list(expected.points), b.names)
            with self.assertRaises(ValueError):
                b.insert_slice(x)
        self.assertEqual(b.slice_label(len(b.slices) - 1), "Nose")
        self.assertEqual(len(b.curve("Rail", TOP)), 5)
        for n in b.names:
            for v in b.longitudinal[n].projections:
                for x in range(0, 1951, 25):
                    self.assertAlmostEqual(
                        value(b.curve(n, v), x), value(original.curve(n, v), x), 8
                    )
        for n, v in (("Deck 1", SIDE), ("Flute", TOP), ("Deck 1", TOP)):
            b.set_projection_editable(n, v, True)
            self.assertEqual([a.p.real for a in b.curve(n, v)], [s.x for s in b.slices])

    def test_extra_guide_anchor_auto(self):
        b = self.b
        for name in ("Rail", "Deck 1"):
            for view in (TOP, SIDE):
                b.set_projection_editable(name, view, True)
                idx = b.insert_projection_knot(name, view, 710)
                p = b.curve(name, view)[idx].p + 2j
                b.change((view, name, idx), "anchor", p)
                before = deepcopy(b.curve(name, view))
                b.set_projection_editable(name, view, False)
                self.assertIn(p, [a.p for a in b.curve(name, view)])
                self.assertEqual(len(b.slices), 5)
                b.set_projection_editable(name, view, True)
                self.assertEqual([a.p for a in b.curve(name, view)], [a.p for a in before])
                self.assertEqual(b.curve(name, view), before)

    def test_slice_split_surfaces(self):
        for sign in (-1, 1):
            for surface, z in (("Deck", 80), ("Bottom", -10)):
                b = Board()
                b.insert_slice(781)
                index = 2
                y = sign * 163
                options = b.section_options(index, y, z)
                self.assertEqual(
                    [o[0] for o in options],
                    [surface, "Deck" if surface == "Bottom" else "Bottom"],
                )
                _, after, t, height = options[0]
                end = b.names[b.names.index(after) + 1]
                old = deepcopy(b.slices)
                b.insert_longitudinal_curve(after, "Channel", t)
                self.assertAlmostEqual(b.slices[index].points["Channel"].p, complex(abs(y), height))
                for original, new in zip(old, b.slices):
                    for f in (0.05, 0.22, 0.67, 0.91):
                        expected = bez(original.points[after], original.points[end], f)
                        k = new.points["Channel"]
                        actual = (
                            bez(new.points[after], k, f / t)
                            if f < t
                            else bez(k, new.points[end], (f - t) / (1 - t))
                        )
                        self.assertAlmostEqual(expected, actual)

    def test_independent_continuous_lengths(self):
        for key in ((SECTION, "Deck 1", 2), (TOP, APEX, 1), (SIDE, DECK, 1)):
            b = Board()
            b.change(key, "mode", "Continuous")
            pts, i = b.chain(*key)
            a = pts[i]
            for part, opposite in (("incoming", "outgoing"), ("outgoing", "incoming")):
                other = getattr(a, opposite)
                vec = getattr(a, part)
                for scale in (1.1, 0.4, 0, 1):
                    b.change(key, part, a.p + vec * scale)
                    self.assertAlmostEqual(getattr(a, part), vec * scale)
                    self.assertAlmostEqual(getattr(a, opposite), other)
                b.change(key, part, a.p + vec * (0.8 + 0.1j))
                self.assertAlmostEqual(abs(getattr(a, opposite)), abs(other))
                ratio = a.incoming / a.outgoing
                self.assertAlmostEqual(ratio.imag, 0)
                self.assertLess(ratio.real, 0)

    def test_continuous_rotation_at_span_limit(self):
        b = self.b
        key = (TOP, APEX, 1)
        b.change(key, "mode", "Continuous")
        pts, i = b.chain(*key)
        a = pts[i]
        span = a.p.real - pts[0].p.real
        b.change(key, "incoming", a.p - span * 0.5 + span * 1j)
        length = abs(a.incoming)
        b.change(key, "outgoing", a.p + 50)
        self.assertAlmostEqual(abs(a.incoming), length)
        self.assertAlmostEqual(a.incoming.real, -span)
        self.assertAlmostEqual((a.incoming / a.outgoing).imag, 0)

    def test_minimum_geometry(self):
        b = self.b
        for n in b.names.copy():
            self.assertFalse(b.can_remove(SECTION, n, 2))
            with self.assertRaises(ValueError):
                b.remove_longitudinal_curve(n)
        for n, v in (
            (APEX, TOP),
            (DECK, SIDE),
            (BASE, SIDE),
            ("Rail", TOP),
            ("Deck 1", SIDE),
        ):
            if n in ("Rail", "Deck 1"):
                b.set_projection_editable(n, v, True)
                while len(b.curve(n, v)) > 3:
                    b.remove_projection_knot(n, v, 1)
            for i in range(3):
                self.assertFalse(b.can_remove(v, n, i))
                with self.assertRaises(ValueError):
                    b.remove_projection_knot(n, v, i)
            self.assertEqual(len(b.curve(n, v)), 3)
        self.assertEqual(len(b.names), 5)

    def test_reverse_split(self):
        b = self.b
        for n, v in ((APEX, TOP), (DECK, SIDE), (BASE, SIDE)):
            before = deepcopy(b.curve(n, v))
            for x in (23, 475, 1093, 1872):
                i = b.insert_projection_knot(n, v, x)
                for end in (0, 3):
                    with self.assertRaises(ValueError):
                        b.remove_projection_knot(n, v, end)
                b.remove_projection_knot(n, v, i)
                for a, p in zip(before, b.curve(n, v)):
                    self.assertEqual(a.p, p.p)
                    for part in ("incoming", "outgoing"):
                        self.assertAlmostEqual(getattr(a, part) or 0, getattr(p, part) or 0, 7)
        old = deepcopy(b.slices)
        b.insert_longitudinal_curve("Deck 1", "Edge", 0.31)
        b.remove_longitudinal_curve("Edge")
        for a, p in zip(old, b.slices):
            for n in b.names:
                for part in ("incoming", "outgoing"):
                    self.assertAlmostEqual(
                        getattr(a.points[n], part) or 0,
                        getattr(p.points[n], part) or 0,
                        8,
                    )

    def test_removal_fit_and_auto_guides(self):
        for n, v in ((APEX, TOP), (BASE, SIDE), (DECK, SIDE)):
            b = Board()
            i = b.insert_projection_knot(n, v, 600)
            b.change((v, n, i), "anchor", b.curve(n, v)[i].p + 12j)
            original = deepcopy(b.curve(n, v))
            plain = deepcopy(original)
            plain.pop(i)
            before = deepcopy(b.slices)
            b.remove_projection_knot(n, v, i)
            fit = b.curve(n, v)

            def mse(pts):
                return sum((value(pts, x) - value(original, x)) ** 2 for x in range(0, 1950, 7))

            self.assertLess(mse(fit), mse(plain))
            self.assertEqual(fit[1].outgoing, original[2].outgoing)
            self.assertEqual(fit[-1], original[-1])
            for other in ("Deck 1", "Rail"):
                self.assertEqual(b.curve(other, v), b.reference_projection(other, v))
                self.assertEqual(
                    [s.points[other].p for s in b.slices],
                    [s.points[other].p for s in before],
                )
            b.change((v, n, 0), "outgoing", fit[0].at("outgoing") + 2j)
            self.assertEqual(b.curve("Rail", v), b.reference_projection("Rail", v))

    def test_fit_preserves_adjacent_spans(self):
        b = self.b
        b.set_projection_editable("Deck 1", TOP, True)
        before = deepcopy(b.curve("Deck 1", TOP))
        others = deepcopy(b.curve("Rail", TOP))
        b.remove_projection_knot("Deck 1", TOP, 2)
        pts = b.curve("Deck 1", TOP)
        self.assertEqual(others, b.curve("Rail", TOP))
        for x in (0, 10, 200, 487, 1463, 1750, 1949):
            self.assertAlmostEqual(value(pts, x), value(before, x), 9)
        for p in pts[1:-1]:
            self.assertAlmostEqual((p.incoming.conjugate() * p.outgoing).imag, 0, 6)

    def test_automatic_all_families_after_insert_edit_and_relock(self):
        b = self.b
        b.insert_longitudinal_curve(DECK, "Shoulder")
        for n in ("Deck 1", "Rail", "Shoulder"):
            for view in (TOP, SIDE):
                b.set_projection_editable(n, view, True)
                b.change((view, n, 1), "anchor", b.curve(n, view)[1].p + 7j)
                b.change((view, n, 2), "mode", "Angular")
                b.change((view, n, 2), "outgoing", 1100 + 15j)
                b.set_projection_editable(n, view, False)
        b.insert_slice(745)
        # Insertion subdivides manual spans exactly. The entire projection,
        # including the new point, stays manual as references change.
        frozen = {
            (n, v): deepcopy(p.curve)
            for n, feature in b.longitudinal.items()
            for v, p in feature.projections.items()
            if not p.editable and not p.tangent_auto
        }
        for view in (TOP, SIDE):
            b.refresh_dependents(view)

        def check():
            for n in b.names:
                for v in b.longitudinal[n].projections:
                    if v not in b.longitudinal[n].editable:
                        if b.projection(n, v).tangent_auto:
                            self.assertEqual(b.curve(n, v), b.reference_projection(n, v))
                        else:
                            self.assertEqual(b.curve(n, v), frozen[n, v])
                            corner = next(p for p in b.curve(n, v) if p.p.real == 975)
                            self.assertEqual(corner.mode, "Angular")
                            self.assertEqual(corner.at("outgoing"), 1100 + 15j)

        check()
        for ref, v in ((APEX, TOP), (BASE, SIDE), (DECK, SIDE)):
            old = deepcopy(b.curve("Shoulder", v))
            b.change((v, ref, 1), "mode", "Continuous")
            b.change((v, ref, 1), "incoming", b.curve(ref, v)[1].at("incoming") + 16j)
            self.assertEqual(old, b.curve("Shoulder", v))
            check()
        b.set_projection_editable("Shoulder", TOP, True)
        manual = deepcopy(b.curve("Shoulder", TOP))
        b.change((TOP, APEX, 0), "outgoing", 75 + 133j)
        self.assertEqual(manual, b.curve("Shoulder", TOP))
        check()
        b.set_projection_editable("Shoulder", TOP, False)
        self.assertEqual(b.curve("Shoulder", TOP), manual)
        b.refresh_dependents(TOP)
        check()

    def test_reference_slopes_at_new_station(self):
        b = self.b
        b.insert_longitudinal_curve("Rail", "Channel")
        for name in ("Deck 1", "Rail", "Channel"):
            a = b.slices[1].points[name]
            b.change((SECTION, name, 1), "anchor", a.p - 35 + 4j)
        i = b.insert_slice(780)
        s = b.slices[i]

        def slope(name, v):
            g = b.curve(name, v)
            dx = 0.0001
            return (value(g, s.x + dx) - value(g, s.x - dx)) / (2 * dx)

        for n in ("Deck 1", "Rail", "Channel"):
            p = s.points[n].p
            ratio = p.real / s.points[APEX].p.real
            fraction = (p.imag - s.points[BASE].p.imag) / (
                s.points[DECK].p.imag - s.points[BASE].p.imag
            )
            for side in ("incoming", "outgoing"):
                t = getattr(b.curve(n, TOP)[i], side)
                v = getattr(b.curve(n, SIDE)[i], side)
                self.assertAlmostEqual(t.imag / t.real, ratio * slope(APEX, TOP), 6)
                self.assertAlmostEqual(
                    v.imag / v.real,
                    (1 - fraction) * slope(BASE, SIDE) + fraction * slope(DECK, SIDE),
                    6,
                )

    def test_collapsed_reference_tangent(self):
        b = self.b
        for n, v in ((APEX, TOP), (DECK, SIDE), (BASE, SIDE)):
            a = b.curve(n, v)[0]
            b.change((v, n, 0), "outgoing", a.p)
            self.assertEqual(a.outgoing, 0)
            for family in ("Deck 1", "Rail"):
                self.assertNotEqual(b.curve(family, v)[0].outgoing, 0)

    def test_slice_deletion_guards(self):
        b = self.b
        for index in (0, 4, -1, 5):
            with self.assertRaises(ValueError):
                b.remove_slice(index)
        b.remove_slice(3)
        b.remove_slice(1)
        self.assertEqual([s.x for s in b.slices], [0, 975, 1950])
        with self.assertRaises(ValueError):
            b.remove_slice(1)
        for n in b.names:
            for v in b.longitudinal[n].projections:
                self.assertGreaterEqual(len(b.curve(n, v)), 3)
        self.assertEqual(b.slice_label(1), "Middle")

    def test_slice_removal_fit(self):
        b = self.b
        b.change((SECTION, "Rail", 2), "anchor", 232 + 7j)
        old = deepcopy(b)
        b.remove_slice(2)
        self.assertEqual(b.slices, old.slices[:2] + old.slices[3:])
        unfit = deepcopy(b)
        for v in (TOP, SIDE):
            unfit.refresh_dependents(v)
            for n in ("Deck 1", "Rail"):
                pts = b.curve(n, v)
                self.assertEqual([p.p.real for p in pts], [0, 487.5, 1462.5, 1950])

                def error(board):
                    return sum(
                        (value(board.curve(n, v), x) - value(old.curve(n, v), x)) ** 2
                        for x in range(488, 1463, 7)
                    )

                self.assertLess(error(b), error(unfit))
                for x in (0, 50, 340, 1500, 1800, 1950):
                    self.assertAlmostEqual(value(pts, x), value(old.curve(n, v), x))
        before = b.curve("Rail", TOP)[1].outgoing
        b.change((TOP, APEX, 0), "outgoing", 120 + 210j)
        new = b.curve("Rail", TOP)[1].outgoing
        self.assertNotAlmostEqual(before.imag / before.real, new.imag / new.real)
        self.assertEqual(b.curve("Rail", TOP), b.reference_projection("Rail", TOP))

    def test_apex_fit_expires_after_manual_edit(self):
        b = self.b
        original = deepcopy(b.curve(APEX, SIDE))
        i = b.insert_slice(1200)
        b.set_projection_editable(APEX, SIDE, True)
        j = i
        b.change((SIDE, APEX, j), "anchor", b.curve(APEX, SIDE)[j].p + 80j)
        b.set_projection_editable(APEX, SIDE, False)
        b.remove_slice(i)
        fitted = deepcopy(b.curve(APEX, SIDE))
        self.assertNotEqual(fitted, original)
        b.set_projection_editable(APEX, SIDE, True)
        self.assertEqual(fitted, b.curve(APEX, SIDE))
        for j, part, dx in ((2, "outgoing", 140), (3, "incoming", -140)):
            b.change((SIDE, APEX, j), part, fitted[j].p + dx)
        self.assertFalse(b.projection(APEX, SIDE).tangent_auto)
        corrected = deepcopy(b.curve(APEX, SIDE))
        for on in (False, True, False):
            b.set_projection_editable(APEX, SIDE, on)
            self.assertEqual(b.curve(APEX, SIDE), corrected)
        b.set_tangent_auto(SIDE, APEX)
        self.assertEqual(b.curve(APEX, SIDE), calculate(b, APEX, SIDE, "original"))

    def test_tangent_flags_and_resets(self):
        for view, name in (
            (SIDE, APEX),
            (TOP, "Rail"),
            (SIDE, "Deck 1"),
            (TOP, "Flute"),
        ):
            b = Board()
            b.insert_longitudinal_curve("Rail", "Flute")
            b.set_projection_editable(name, view, True)
            pts = b.curve(name, view)
            b.change((view, name, 1), "anchor", pts[1].p + 2j)
            self.assertTrue(b.projection(name, view).tangent_auto)
            b.change((view, name, 1), "mode", "Angular")
            b.change((view, name, 2), "outgoing", pts[2].p + 93 - 51j)
            self.assertFalse(b.projection(name, view).tangent_auto)
            manual = deepcopy(pts[2])
            b.set_projection_editable(name, view, False)
            anchor = b.slices[2].points[name].p
            b.change((SECTION, name, 2), "anchor", anchor + 3 + 3j)
            moved = b.curve(name, view)[2]
            self.assertEqual(moved.p, manual.p + 3j)
            self.assertEqual((moved.incoming, moved.outgoing), (manual.incoming, manual.outgoing))
            corner = deepcopy(b.curve(name, view)[1])
            b.set_tangent_auto(view, name)
            b.set_projection_editable(name, view, True)
            self.assertTrue(b.projection(name, view).tangent_auto)
            self.assertEqual(b.curve(name, view)[1], corner)
            self.assertEqual(b.curve(name, view), calculate(b, name, view, "original"))

    def test_no_ownership_from_structural_edits(self):
        b = self.b
        b.set_projection_editable("Rail", TOP, True)
        i = b.insert_projection_knot("Rail", TOP, 685)
        b.change((TOP, "Rail", i), "anchor", 685 + 110j)
        b.remove_projection_knot("Rail", TOP, i)
        self.assertTrue(b.projection("Rail", TOP).tangent_auto)
        fitted = deepcopy(b.curve("Rail", TOP))
        b.set_projection_editable("Rail", TOP, False)
        self.assertEqual(b.curve("Rail", TOP), fitted)
        b.set_tangent_auto(TOP, "Rail")
        self.assertEqual(b.curve("Rail", TOP), calculate(b, "Rail", TOP, "original"))

    def test_removal_fit_is_local_to_current_geometry(self):
        b = self.b
        b.insert_longitudinal_curve("Rail", "Channel")
        i = b.insert_slice(1200)
        for name in ("Deck 1", "Rail", "Channel"):
            b.change((SECTION, name, i), "anchor", 90 + 80j)
        clean = Board()
        clean.insert_longitudinal_curve("Rail", "Channel")
        b.remove_slice(i)
        for view in (TOP, SIDE):
            for name in ("Deck 1", "Rail", "Channel"):
                with self.subTest(name=name, view=view):
                    board = deepcopy(b)
                    expected = clean.curve(name, view)
                    self.assertNotEqual(board.curve(name, view), expected)
                    fitted = deepcopy(board.curve(name, view))
                    board.set_projection_editable(name, view, True)
                    board.set_projection_editable(name, view, False)
                    self.assertEqual(board.curve(name, view), fitted)
                    key = (SECTION, name, 2)
                    pos = b.slices[2].points[name].p
                    b.change(key, "anchor", pos + (1 if view == TOP else 1j))
                    b.change(key, "anchor", pos)
                    self.assertEqual(b.curve(name, view), expected)

    def test_slice_removal_shared_x(self):
        b = self.b
        b.insert_longitudinal_curve("Rail", "Channel")
        b.set_projection_editable("Deck 1", TOP, True)
        b.insert_projection_knot("Deck 1", TOP, 716)
        b.set_projection_editable("Deck 1", TOP, False)
        b.set_projection_editable("Channel", SIDE, True)
        b.change((SIDE, "Channel", 1), "incoming", 370 + 18j)
        b.set_projection_editable("Channel", SIDE, False)
        b.set_projection_editable("Rail", SIDE, True)
        b.insert_projection_knot("Rail", SIDE, 716)
        active = deepcopy(b.curve("Rail", SIDE))
        i = b.insert_slice(716)
        b.remove_slice(i)
        self.assertEqual(active, b.curve("Rail", SIDE))
        self.assertTrue(all(s.x != 716 and "Channel" in s.points for s in b.slices))
        for on in (False, True):
            b.set_projection_editable("Deck 1", TOP, on)
            b.set_projection_editable("Channel", SIDE, on)
            self.assertIn(716, [a.p.real for a in b.curve("Deck 1", TOP)])
            self.assertNotIn(716, [a.p.real for a in b.curve("Channel", SIDE)])
        self.assertEqual(len(b.slices), 5)
