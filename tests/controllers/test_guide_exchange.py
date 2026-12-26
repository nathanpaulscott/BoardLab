"""Atomic file exchange, metadata and independent guide history."""

import unittest

from boardlab.application import BoardLabApplication
from boardlab.model.entities import BASE, DECK, SIDE, TOP
from boardlab.model.guides import LOWER, UPPER
from boardlab.units import Units


class GuideExchange(unittest.TestCase):
    def setUp(self):
        self.app = BoardLabApplication()
        self.g = self.app.guides
        self.board = self.app.document.board

    def test_all_sets_and_one_undo(self):
        g = self.g
        g.select_target(SIDE, DECK)
        g.units.update({g.ref(SIDE): Units(3, 32), TOP: Units(1)})
        g.along[g.ref(SIDE)] = True
        self.app.selection.station(1)
        for key in (TOP, SIDE, UPPER, LOWER):
            g.replace(key, (45.12345678 + 20j, 100 + 19j))
        text = g.export_csv(Units(), SIDE, [1, 0])
        dest = BoardLabApplication()
        other = dest.guides
        old = dest.selection.state.station
        other.replace(TOP, (2j,))
        other.import_csv(text, UPPER, Units(2))
        self.assertEqual(dest.selection.state.station, 1)
        self.assertEqual(other.along, g.along)
        self.assertEqual(other.targets, g.targets)
        self.assertEqual(other.units[other.ref(SIDE)], Units(3, 32))
        for key in (TOP, SIDE, UPPER, LOWER):
            expected = g.points(key)
            if key == SIDE:
                expected = expected[::-1]
            self.assertEqual(len(other.points(key)), 2)
            for actual, want in zip(other.points(key), expected):
                self.assertAlmostEqual(actual, want)
        other.travel()
        self.assertEqual(dest.document.board.guides, {TOP: (2j,)})
        self.assertEqual(dest.selection.state.station, old)
        self.assertFalse(other.units)
        self.assertFalse(other.along[SIDE])
        self.assertEqual(other.targets[SIDE], BASE)
        other.travel(True)
        self.assertEqual(
            other.export_csv(Units(), TOP, [0, 1]).splitlines()[0], text.splitlines()[0]
        )
        self.assertEqual(len(other.visible_sets()), 4)
        self.assertEqual(other.targets[SIDE], DECK)

    def test_two_side_targets_csv_history_and_partial_import(self):
        g = self.g
        bottom = (100 + 15j, 900 + 3j)
        deck = (100 + 85j, 900 + 72j)
        g.replace(SIDE, bottom)
        g.select_target(SIDE, DECK)
        g.replace(SIDE, deck)
        g.select_target(SIDE, BASE)
        g.travel()
        self.assertEqual(g.points(SIDE), bottom)
        g.select_target(SIDE, DECK)
        self.assertFalse(g.points(SIDE))
        g.travel(True)
        self.assertEqual(g.points(SIDE), deck)
        text = g.export_csv(Units(), SIDE, [1, 0])
        other = BoardLabApplication().guides
        other.import_csv(text, SIDE, Units())
        self.assertEqual(other.points(SIDE), bottom)
        other.select_target(SIDE, DECK)
        self.assertEqual(other.points(SIDE), deck[::-1])
        other.travel()
        self.assertFalse(other.points(SIDE))
        other.select_target(SIDE, DECK)
        self.assertFalse(other.points(SIDE))
        other.travel(True)
        partial = text.splitlines()[0] + "\nSide,,cm,False,Stringer top,10,,9"
        other.import_csv(partial, SIDE, Units())
        self.assertEqual(other.points(SIDE), (100 + 90j,))
        other.select_target(SIDE, BASE)
        self.assertEqual(other.points(SIDE), bottom)

    def test_shared_boundary_conflict_and_drag_cancellation_are_atomic(self):
        g = self.g
        station = self.app.selection.state.station
        edge = g.endpoint(UPPER, float("inf")).real
        common = complex(edge, 19)
        g.place(UPPER, common)
        original = g.visible_sets()
        history = len(g.past)
        for cancel in (True, False):
            g.begin(LOWER, 0)
            g.move(common - 12)
            self.assertFalse(g.points(UPPER))
            if cancel:
                g.finish(True)
            else:
                self.app.selection.station(1)
                self.app.selection.station(station)
            self.assertEqual(g.visible_sets(), original)
        x = self.board.slices[station].x
        text = (
            "View,Surface,Units,XAlongStringer,TargetCurve,X,Y,Z\n"
            f"Slice,Upper,mm,,,{x},{edge},20\nSlice,Lower,mm,,,{x},{edge},22"
        )
        with self.assertRaisesRegex(ValueError, "disagree"):
            g.import_csv(text, LOWER, Units())
        self.assertEqual(g.visible_sets(), original)
        self.assertEqual(len(g.past), history)

    def test_partial_import_and_plain_pairs(self):
        g = self.g
        g.replace(UPPER, (4 + 5j,))
        text = g.export_csv(Units(1), TOP, [])
        g.replace(SIDE, (1j,))
        g.replace(UPPER, ())
        g.import_csv(text, SIDE, Units())
        self.assertEqual(g.points(SIDE), (1j,))
        self.assertEqual(g.points(UPPER), (4 + 5j,))
        g.import_csv("Y,Z\n1,2", UPPER, Units())
        self.assertEqual(g.points(UPPER), (10 + 20j,))

    def test_invalid_last_set_cannot_partially_commit(self):
        g = self.g
        with self.assertRaises(ValueError):
            g.export_csv(Units(), TOP, [])
        g.replace(TOP, (30j,))
        g.replace(LOWER, (20 + 1j,))
        text = g.export_csv(Units(), TOP, [0])
        g.replace(TOP, (12j,))
        original = self.board.guides.copy()
        count = len(g.past)
        for invalid in (
            text + text.splitlines()[-1],
            text.replace("False", "maybe"),
            text.replace("Apex", "Missing"),
            text.replace("20.0,1.0", "20.0,nan"),
            text.replace("Lower,mm,,,", "Lower,mm,,,bad"),
            text + text.splitlines()[-1].replace("mm", "bad"),
        ):
            with self.assertRaises(ValueError):
                g.import_csv(invalid, SIDE, Units())
            self.assertEqual(self.board.guides, original)
            self.assertFalse(g.units)
            self.assertEqual(len(g.past), count)

    def test_slice_xyz_roundtrip_and_nearest_undo(self):
        g = self.g
        g.replace(UPPER, (100 + 22j,))
        g.replace(LOWER, (100 + 2j,))
        g.units[g.ref(LOWER)] = Units(3, 64)
        old = self.app.selection.state.station
        x = self.board.slices[old].x
        data = g.export_csv(Units(1), SIDE, [])
        header, upper, lower = data.splitlines()
        self.assertEqual(header, "View,Surface,Units,XAlongStringer,TargetCurve,X,Y,Z")
        self.assertEqual(upper.split(",")[5:], [str(x / 10), "10.0", "2.2"])
        self.assertAlmostEqual(float(lower.split(",")[5]), x / 25.4)
        self.assertIsNone(g.import_csv(data, TOP, Units()))
        target = self.board.slices[1].x
        row = f"Slice,Upper,cm,,,{(target + 1) / 10},7,3"
        notice = g.import_csv(header + "\n" + row, TOP, Units())
        self.assertIsNotNone(notice)
        self.assertAlmostEqual(notice[0], target + 1)
        self.assertEqual(notice[1], target)
        self.assertEqual(self.app.selection.state.station, 1)
        self.assertEqual(g.points(UPPER), (70 + 30j,))
        self.assertFalse(g.points(LOWER))
        g.travel()
        self.assertAlmostEqual(g.points(LOWER)[0], 100 + 2j)
        self.assertEqual(self.app.selection.state.station, old)
        g.travel(True)
        self.assertEqual(self.app.selection.state.station, 1)

    def test_legacy_slice_and_bad_station(self):
        header = "View,Surface,Units,XAlongStringer,TargetCurve,SliceX_mm,X,Y,Z\n"
        x = self.board.slices[1].x
        self.assertIsNone(self.g.import_csv(header + f"Slice,Upper,cm,,,{x},,2,3", SIDE, Units()))
        self.assertEqual(self.app.selection.state.station, 1)
        self.assertEqual(self.g.points(UPPER), (20 + 30j,))
        header = header.replace("SliceX_mm,", "")
        for value in ("nan", "inf", "", "-inf"):
            with self.assertRaises(ValueError):
                self.g.import_csv(header + f"Slice,Lower,mm,,,{value},2,3", SIDE, Units())
        with self.assertRaises(ValueError):
            self.g.import_csv(
                header + "Slice,Upper,mm,,,1,2,3\nSlice,Lower,mm,,,2,3,1", TOP, Units()
            )
        self.assertFalse(self.g.points(LOWER))

    def test_independent_stations_export_import_and_undo(self):
        g = self.g
        for i in (1, 3):
            self.app.selection.station(i)
            self.assertFalse(g.points(UPPER))
            g.replace(UPPER, (20 + i * 1j, 80 + 30j))
            g.replace(LOWER, (30 - i * 1j,))
            g.units[g.ref(UPPER)] = Units(i)
        data = g.export_csv(Units(), UPPER, [1, 0])
        self.assertEqual(len(data.splitlines()), 7)
        other = BoardLabApplication()
        dest = other.guides
        other.selection.station(2)
        dest.replace(UPPER, (15j,))
        dest.import_csv(data, SIDE, Units())
        self.assertEqual(other.selection.state.station, 1)
        self.assertAlmostEqual(dest.points(UPPER)[0], 20 + 1j)
        self.assertEqual(dest.points(LOWER), (30 - 1j,))
        other.selection.station(3)
        self.assertAlmostEqual(dest.points(UPPER)[0], 80 + 30j)
        self.assertEqual(dest.points(LOWER), (30 - 3j,))
        dest.travel()
        self.assertEqual(other.selection.state.station, 2)
        self.assertEqual(dest.points(UPPER), (15j,))
        for i in (1, 3):
            self.assertFalse(other.document.board.slices[i].guides)
        dest.travel(True)
        self.assertEqual(dest.points(LOWER), (30 - 3j,))

    def test_guide_identity_after_insert_remove_and_scale(self):
        a = self.app
        a.selection.station(2)
        g = a.guides
        g.replace(UPPER, (30 + 8j,))
        a.editing.add_slice_at(self.board.slices[1].x / 2)
        self.assertFalse(g.points(UPPER))
        a.selection.station(3)
        self.assertEqual(g.points(UPPER), (30 + 8j,))
        a.editing.scale_board(1.2)
        g.replace(UPPER, (10j,))
        a.history.undo()
        self.assertEqual(g.points(UPPER), (10j,))
        a.editing.remove_slice_at(3)
        self.assertFalse(g.points(UPPER))
        a.history.undo()
        self.assertEqual(g.points(UPPER), (10j,))
        g.travel()
        self.assertEqual(g.points(UPPER), (30 + 8j,))
