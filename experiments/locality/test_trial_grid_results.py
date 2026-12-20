"""A repetition can only confirm an error if the held-out votes identify it."""
from unittest import TestCase

from . import trial_grid_results as study
from .device_votes import AC, TLE
from collect import Invalid


def votes(answer):
    return {"cpu0": [AC, answer, answer], "cpu2": [TLE, answer, answer]}


class RepeatedGrid(TestCase):
    def test_repeated_submission_failure_needs_a_common_input_for_eight_votes(self):
        a, b = names = ["test/gcc-a/first", "test/gcc-a/second"]
        times = [1_000_000] * 4
        selected = dict(grids={"test": [2, 8]},
                        targets=[dict(program="test/gcc-a", ms=2, peaks_ns=times, native=TLE)])
        specs = [dict(case=n, fixed={2: "low", 8: "high"}) for n in names]
        initial = {(n, ms): votes(AC) for n in names for ms in (2, 8)}
        new = dict(initial)
        initial[a, 2], new[b, 2] = votes(TLE), votes(TLE)
        controls = {n: [4_000_000] * 4 for n in names}
        data = dict(votes=initial, native=controls, readings=dict(worker={n: times for n in names}))

        def compare():
            target, high = study.decisions(selected, specs, data, (new, controls))
            self.assertEqual(high["role"], "controls")
            self.assertEqual(high["pooled"], AC)
            self.assertEqual(target["original"], TLE)
            return target

        first = compare()
        self.assertEqual(first["repeat"], TLE)
        self.assertIsNone(first["pooled"])
        self.assertEqual(first["same_input_timeouts"], [])
        new[a, 2] = votes(TLE)
        self.assertEqual(compare()["same_input_timeouts"], [a])
        new[a, 2] = new[b, 2] = votes(AC)
        self.assertEqual(compare()["repeat"], AC)
        selected["targets"][0]["native"] = AC
        with self.assertRaisesRegex(Invalid, "selection"):
            compare()

    def test_tally_keeps_split_predictions_separate(self):
        rows = [dict(repeat=verdict, ms=2, peaks_ns=times) for verdict, times in (
            (None, [1] * 4), (TLE, [2_000_000] * 4), (AC, [2_000_000] * 4),
            (AC, [2_000_001] * 4), (AC, [1, 1, 1, 2_000_001]))]
        self.assertEqual(study.tally(rows, "repeat"),
                         dict(correct=1, missed_timeouts=1, false_timeouts=1, split_prediction=1, mixed=1))

    def test_archives_match_the_plan_and_both_directions(self):
        for cpu in (True, 1, 2.0):
            with self.assertRaisesRegex(Invalid, "CPU"):
                study.read(cpu)
        report = study.score()
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual((report["problems"], report["cases"], report["native_launches"]), (6, 184, 2592))
        self.assertEqual(len(report["rows"]), 56)
        self.assertEqual(report["control_change"]["censored"], 0)
        outcomes = report["outcomes"]
        self.assertEqual(outcomes["targeted"]["original"]["missed_timeouts"], 11)
        for phase in ("repeat", "pooled"):
            self.assertEqual(outcomes["targeted"][phase],
                             dict(correct=0, missed_timeouts=9, false_timeouts=0, split_prediction=0, mixed=2))
            self.assertEqual(outcomes["controls"][phase]["correct"], 24)
        self.assertEqual(outcomes["others"]["pooled"]["mixed"], 12)
        targets = {r["program"]: r for r in report["rows"] if r["role"] == "targeted"}
        self.assertEqual({k for k, r in targets.items() if r["pooled"] is None},
                         {"rainfall/rust-split", "drift/rust-diagonal"})
        self.assertTrue(all(bool(r["same_input_timeouts"]) == (r["pooled"] == TLE) for r in targets.values()))
        self.assertIsNone(targets["credits/rust-weighted"]["control_projection"])
        self.assertEqual(targets["credits/rust-weighted"]["repeat"], TLE)
        self.assertEqual(targets["drift/rust-diagonal"]["control_projection"], TLE)
        self.assertIsNone(targets["drift/rust-diagonal"]["repeat"])
