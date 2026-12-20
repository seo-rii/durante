"""Check the factor-of-two selection and per-problem control deadlines."""
from unittest import TestCase

from . import trial_grid_recheck as study
from .device_votes import AC, TLE
from collect import Invalid


MS = 1_000_000


def row(program, ms, native, peaks):
    return dict(program=program, limit_ms=ms, native=native, peaks=dict(worker=peaks))


class GridRecheck(TestCase):
    def test_boundaries_sorted_targets_and_control_from_another_build(self):
        miss = [MS, 2 * MS, MS + 1, MS]
        false = [5 * MS, 6 * MS, 4 * MS + 1, 7 * MS]
        rows = [
            row("task/gcc-b", 8, TLE, miss),
            row("task/gcc-a", 2, AC, false),
            row("task/gcc-b", 4, TLE, miss),
            row("task/gcc-c", 4, TLE, [MS, MS, MS, 2 * MS + 1]),
            row("task/gcc-d", 2, AC, [5 * MS, 4 * MS, 5 * MS, 5 * MS]),
            row("task/gcc-c", 16, None, [MS] * 4),
            row("task/gcc-d", 64, AC, [5 * MS] * 4),
            row("other/gcc-a", 16, None, [MS] * 4),
            row("other/gcc-b", 32, AC, [MS] * 4),
        ]
        expected = dict(targets=[
            dict(program="task/gcc-a", ms=2, native=AC, peaks_ns=false),
            dict(program="task/gcc-b", ms=4, native=TLE, peaks_ns=miss),
            dict(program="task/gcc-b", ms=8, native=TLE, peaks_ns=miss),
        ], grids={"task": [2, 4, 8, 64]})
        self.assertEqual(study.plan(rows), expected)
        self.assertEqual(study.plan(rows[::-1]), expected)

    def test_shared_deadline_and_maximum_appear_once_per_problem(self):
        rows = [row("x/gcc-a", 4, TLE, [MS] * 4), row("x/gcc-b", 4, TLE, [MS] * 4),
                row("y/gcc-a", 2, TLE, [MS] * 4), row("y/gcc-b", 8, AC, [MS] * 4)]
        selected = study.plan(rows)
        self.assertEqual(selected["grids"], {"x": [4], "y": [2, 8]})
        self.assertEqual(len(selected["targets"]), 3)

    def test_reject_duplicate_or_invalid_observations(self):
        valid = row("task/gcc-a", 4, TLE, [MS] * 4)
        with self.assertRaises(Invalid):
            study.plan([valid, dict(valid, native=None)])
        for ms, native, peaks in (
            (0, TLE, [MS] * 4), (True, TLE, [MS] * 4), (4, "unknown", [MS] * 4),
            (4, AC, [MS] * 3), (4, TLE, [MS] * 5),
            (4, TLE, [MS, 0, MS, MS]), (4, AC, [MS, MS, MS, True]),
        ):
            with self.subTest(ms=ms, native=native, peaks=peaks), self.assertRaises(Invalid):
                study.plan([valid, row("task/gcc-b", ms, native, peaks)])

    def test_registered_selection(self):
        selected = study.selection()
        problems = {"prefixes", "branch-layout", "keyslots", "rainfall", "credits", "drift"}
        self.assertEqual(selected["grids"].keys(), problems)
        self.assertEqual(len(selected["targets"]), 11)
        self.assertEqual({t["native"] for t in selected["targets"]}, {TLE})
        self.assertEqual({t["program"].split("/")[0] for t in selected["targets"]}, problems)
        cases = study.registered(selected)
        self.assertEqual(len(cases), 184)
        self.assertEqual(len({s["case"] for s in cases}), 184)
        self.assertEqual(6 * sum(len(s["fixed"]) for s in cases), 2592)
        for problem, grid in selected["grids"].items():
            group = [s for s in cases if s["problem"] == problem]
            self.assertEqual(len({s["binary_sha256"] for s in group}), 4)
            for spec in group:
                self.assertEqual(list(spec["fixed"]), grid)
        selected["grids"]["credits"] = [31, 256]
        with self.assertRaisesRegex(Invalid, "deadline grid"):
            study.registered(selected)
