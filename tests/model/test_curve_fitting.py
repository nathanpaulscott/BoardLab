"""Fitting constraints are model rules, independent of any dialog settings."""

from unittest import TestCase

from boardlab.io.s3dx import load_s3dx, save_s3dx
from boardlab.io.shape3d import load_shape
from boardlab.model.bezier import value
from boardlab.model.board import Board
from boardlab.model.curve_fitting import FitOptions, Variables, fit, install, residuals, statistics
from boardlab.model.entities import APEX, BASE, SECTION, SIDE, TOP
from boardlab.model.guides import BOTH, LOWER, UPPER
from tests.fixtures import LEGACY_BOARD


def trial(board, options):
    """Perturb every permitted degree of freedom, independent of numerical convergence."""
    variables = Variables(board, options)
    return install(board, options, variables.build([x + 0.1 for x in variables.initial]))


def modes(board):
    """Capture point types in both editable and dependent geometry."""
    result = {(SECTION, i): [p.mode for p in s.curve] for i, s in enumerate(board.slices)}
    for name, feature in board.longitudinal.items():
        for view, projection in feature.projections.items():
            result[view, name] = [p.mode for p in projection.curve]
    return result


class FitConstraints(TestCase):
    def test_fixed_x_including_passive_knot_and_moving_end_measurements(self):
        for view, name in ((SIDE, BASE), (TOP, APEX)):
            with self.subTest(view=view):
                b = Board()
                i = b.insert_projection_knot(name, view, 402)
                b.change((view, name, i), "mode", "Passive")
                o = FitOptions(view, name, 2)
                old = o.chain(b)
                b.guides[view] = tuple(complex(x, value(old, x) + 4) for x in range(0, 1951, 150))
                saved = save_s3dx(b)
                candidate = fit(b, o)
                pts = o.chain(candidate)
                self.assertEqual(saved, save_s3dx(b))
                self.assertEqual(candidate.guides, b.guides)
                self.assertEqual(modes(candidate), modes(b))
                self.assertEqual([p.p.real for p in old], [p.p.real for p in pts])
                for j in (0, -1):
                    self.assertLess(abs(pts[j].p - old[j].p - 4j), 0.5)
                    anchor = candidate.slices[j].points[name].p
                    self.assertEqual(anchor.real if view == TOP else anchor.imag, pts[j].p.imag)
                self.assertNotEqual(pts[i].passive_u, old[i].passive_u)
                self.assertNotEqual(pts[i + 1].p.imag, old[i + 1].p.imag)
                self.assertLess(statistics(residuals(candidate, o))[0], 2)
                for standard in (True, False):
                    result, _, warning = load_s3dx(save_s3dx(candidate), standard)
                    self.assertIsNone(warning)
                    self.assertEqual(o.chain(result)[i].mode, "Passive")
                    self.assertAlmostEqual(o.chain(result)[i].p, pts[i].p, places=6)

    def test_top_fit_starts_at_vertical_tangent_bound(self):
        # A vertical Angular tail handle starts exactly at its rotation limit.
        # An all-zero vector of deltas formerly stopped this fit after one tiny step.
        b = load_shape(LEGACY_BOARD.read_bytes())
        o = FitOptions(TOP, APEX, 3)
        b.guides[TOP] = (200 + 130j, 500 + 225j, 800 + 256j, 1200 + 232j, 1600 + 109j)
        original = o.chain(b)
        b.guides[TOP] += (original[0].p, original[-1].p)
        self.assertEqual(original[0].outgoing.real, 0)
        result = fit(b, o)
        self.assertLess(statistics(residuals(result, o))[0], 1.0)
        fitted = o.chain(result)
        for j in (0, -1):
            self.assertGreaterEqual(fitted[j].p.imag, 0)
            self.assertEqual(result.slices[j].points[APEX].p.real, fitted[j].p.imag)
        self.assertEqual([p.p.real for p in original], [p.p.real for p in fitted])
        self.assertEqual(modes(b), modes(result))

    def test_slice_ownership_and_stringers(self):
        b = Board()
        o = FitOptions(BOTH, "", 2)
        original = o.chain(b)
        for locked in (False, True):
            b.set_projection_editable("Deck 1", TOP, locked)
            b.set_projection_editable("Rail", SIDE, locked)
            b.set_projection_editable(APEX, SIDE, locked)
            candidate = trial(b, o)
            expected = modes(b)
            expected[SECTION, 2][0] = expected[SECTION, 2][-1] = "Angular"
            self.assertEqual(modes(candidate), expected)
            for name, old, new in zip(b.names, original, o.chain(candidate)):
                _, z = b.projection_locks(SECTION, name, 2)
                self.assertEqual(old.p.real, new.p.real, name)
                self.assertEqual(old.p.imag == new.p.imag, z, name)
            self.assertNotEqual(original[0].outgoing, o.chain(candidate)[0].outgoing)
            self.assertNotEqual(original[-1].incoming, o.chain(candidate)[-1].incoming)

    def test_passive_ownership_preserves_the_free_axis(self):
        for view in (TOP, SIDE):
            with self.subTest(view=view):
                b = load_shape(LEGACY_BOARD.read_bytes())
                b.set_projection_editable("Bot 1", view, True)
                result = trial(b, FitOptions(LOWER, "", 3))
                for name in ("Rail", "Bot 2", "Bot 1"):
                    old = b.slices[3].points[name]
                    new = result.slices[3].points[name]
                    self.assertEqual(new.mode, old.mode)
                    self.assertEqual(new.p.real, old.p.real)
                    self.assertEqual(new.p.imag == old.p.imag, view == SIDE)
                save_s3dx(result)

    def test_nose_and_tail_slices_hold_all_anchors(self):
        for b in (Board(), load_shape(LEGACY_BOARD.read_bytes())):
            for index in (0, len(b.slices) - 1, -1):
                o = FitOptions(BOTH, "", index)
                candidate = trial(b, o)
                self.assertEqual([p.p for p in o.chain(candidate)], [p.p for p in o.chain(b)])
                expected = modes(b)
                modes_here = expected[SECTION, index % len(b.slices)]
                for i in (0, -1):
                    neighbor = 1 if i == 0 else -2
                    if modes_here[i] == "Horizontal" and modes_here[neighbor] != "Passive":
                        modes_here[i] = "Angular"
                self.assertEqual(modes(candidate), expected)
                self.assertNotEqual(o.chain(candidate), o.chain(b))

    def test_fixed_slice_handles_and_modes(self):
        b = Board()
        for name, part, axis in (
            (b.names[0], "outgoing", 1),
            (APEX, "incoming", 1j),
            (APEX, "outgoing", -1j),
            (BASE, "incoming", 1),
        ):
            key = (SECTION, name, 2)
            p = b.slices[2].points[name]
            old = p.p
            if name == APEX:
                for mode in ("Angular", "Continuous"):
                    with self.assertRaisesRegex(ValueError, "Vertical"):
                        b.change(key, "mode", mode)
                    self.assertEqual(p.mode, "Vertical")
            else:
                for mode in ("Continuous", "Vertical", "Fixed angle"):
                    with self.assertRaisesRegex(ValueError, "Horizontal or Angular"):
                        b.change(key, "mode", mode)
                b.change(key, "mode", "Angular")
                b.change(key, part, p.p + 20 + 9j)
                self.assertEqual(getattr(p, part), 20 + 9j)
                b.change(key, "anchor", old + 10 + 3j)
                self.assertEqual(p.p, old)
                b.change(key, "mode", "Horizontal")
                self.assertEqual(getattr(p, part), abs(20 + 9j))
            with self.assertRaisesRegex(ValueError, "must remain active"):
                b.change(key, "mode", "Passive")
            self.assertEqual(p.mode, "Vertical" if name == APEX else "Horizontal")
            b.change(key, part, old + axis * (20 + 9j))
            self.assertAlmostEqual(getattr(p, part), 20 * axis)
            b.change(key, part, old - 5 * axis)
            self.assertEqual(getattr(p, part), 0)
            self.assertEqual(p.p, old)

    def test_shared_apex_stays_vertical_and_preserves_other_arm(self):
        b = Board()
        with self.assertRaisesRegex(ValueError, "Vertical"):
            b.change((SECTION, APEX, 2), "mode", "Continuous")
        for surface, other in ((UPPER, "outgoing"), (LOWER, "incoming")):
            old = b.slices[2].points[APEX]
            new = trial(b, FitOptions(surface, "", 2)).slices[2].points[APEX]
            self.assertEqual(new.p.real, old.p.real)
            self.assertAlmostEqual(new.p.imag, old.p.imag + 0.1)
            self.assertEqual(new.mode, "Vertical")
            self.assertEqual(getattr(new, other), getattr(old, other))
            self.assertAlmostEqual(abs(getattr(new, other)), abs(getattr(old, other)))
            ratio = new.incoming / new.outgoing
            self.assertAlmostEqual(ratio.imag, 0)
            self.assertLess(ratio.real, 0)

    def test_angular_arms_rotate_independently_and_locked_directions_stay_fixed(self):
        b = Board()
        b.change((SECTION, "Deck 1", 2), "mode", "Angular")
        b.change((SECTION, "Rail", 2), "mode", "Fixed angle")
        o = FitOptions(BOTH, "", 2)
        v = Variables(b, o)
        coords = [
            x + (0.2 if key == (1, "incoming_angle") else 0.1)
            for x, key in zip(v.initial, v.parameters)
        ]
        old = o.chain(b)
        new = v.build(coords)
        self.assertNotAlmostEqual(
            new[1].incoming / old[1].incoming, new[1].outgoing / old[1].outgoing
        )
        for i in (0, 2, 3, 4):
            for part in ("incoming", "outgoing"):
                arm = getattr(old[i], part)
                if arm:
                    ratio = getattr(new[i], part) / arm
                    self.assertAlmostEqual(abs(ratio), 1.1)
                    if i in (0, 4):
                        self.assertNotEqual(ratio.imag, 0)
                    else:
                        self.assertAlmostEqual(ratio, 1.1)

    def test_zero_handle_can_grow_and_absent_handles_stay_absent(self):
        b = Board()
        o = FitOptions(BOTH, "", 2)
        old = o.chain(b)
        old[0].outgoing = old[1].incoming = old[2].outgoing = 0j
        new = o.chain(trial(b, o))
        self.assertIsNone(new[0].incoming)
        self.assertIsNone(new[-1].outgoing)
        self.assertGreater(new[0].outgoing.real, 0)
        self.assertGreater(new[0].outgoing.imag, 0)
        self.assertAlmostEqual((new[1].incoming / new[1].outgoing).imag, 0)
        self.assertLess((new[1].incoming / new[1].outgoing).real, 0)
        self.assertEqual(new[2].outgoing.real, 0)
        self.assertLess(new[2].outgoing.imag, 0)

    def test_rocker_update_retains_passive_section_points_and_automatic_modes(self):
        b = load_shape(LEGACY_BOARD.read_bytes())
        candidate = trial(b, FitOptions(SIDE, BASE, 3))
        self.assertEqual(modes(candidate), modes(b))
        self.assertNotEqual(candidate.slices[3].points["Bot 1"].p, b.slices[3].points["Bot 1"].p)
        for old, new in zip(b.slices, candidate.slices):
            self.assertEqual([p.p.real for p in old.curve], [p.p.real for p in new.curve])
        for standard in (True, False):
            result, _, warning = load_s3dx(save_s3dx(candidate), standard)
            self.assertIsNone(warning)
            self.assertEqual(modes(result), modes(b))

    def test_passive_dependent_projection_keeps_parent_tangents(self):
        b = Board()
        b.set_projection_editable("Rail", TOP, True)
        i = b.insert_projection_knot("Rail", TOP, 600)
        b.change((TOP, "Rail", i), "mode", "Passive")
        b.set_projection_editable("Rail", TOP, False)
        candidate = trial(b, FitOptions(TOP, APEX, 2))
        self.assertEqual(modes(candidate), modes(b))
        for k in (i - 1, i + 1):
            old, new = b.curve("Rail", TOP)[k], candidate.curve("Rail", TOP)[k]
            self.assertEqual((new.incoming, new.outgoing), (old.incoming, old.outgoing))
