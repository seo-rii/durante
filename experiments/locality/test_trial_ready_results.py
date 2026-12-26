"""Regression tests for the common comparison across both target-ready recordings."""
from unittest import TestCase

from . import (default_model as model, trial_client_comparison as comparison, trial_indexed_results,
               trial_ready, trial_ready_results as study)
from .device_votes import AC, TLE
from collect import Invalid


def votes(answer):
    return {cpu: [AC, answer, answer] for cpu in ("cpu0", "cpu2")}


class ReadyDecisions(TestCase):
    def test_the_same_late_input_must_be_confirmed_in_both_rounds(self):
        a, b = "first/build/a", "first/build/b"
        first = {(a, 2): votes(TLE), (b, 2): votes(AC)}
        second = {(a, 2): votes(AC), (b, 2): votes(TLE)}
        controls = {n: [1_800_000] * 4 for n in (a, b)}
        close = {n: [2_000_000] * 4 for n in controls}
        data = dict(votes=first, native=controls,
                    readings=dict(installed=close, base=close, plus={a: [2_000_001] * 4, b: close[b]}))
        report = study.evaluate(data, (second, controls))
        row, = report["rows"]
        self.assertEqual((row["original"], row["repeat"], row["pooled"]), (TLE, TLE, None))
        self.assertEqual(report["conversion_limits"]["plus"]["excluded"], 1)
        self.assertEqual(report["changes"]["base"]["corrected_timeouts"], [])
        second[a, 2] = votes(TLE)
        report = study.evaluate(data, (second, controls))
        for arm in ("installed", "base"):
            self.assertEqual(report["changes"][arm]["corrected_timeouts"],
                             [dict(case="first/build", ms=2, native=TLE, matching_inputs=[a])])
        data["readings"]["plus"] = {a: close[a], b: [2_000_001] * 4}
        report = study.evaluate(data, (second, controls))
        cause, = report["changes"]["base"]["corrected_timeouts"]
        self.assertEqual(cause["matching_inputs"], [])
        with self.assertRaisesRegex(Invalid, "baseline"):
            trial_indexed_results.changes(report, {}, baseline="plus")

    def test_one_function_can_have_more_errors_than_separate_grid_conversions(self):
        def row(program, ms, answer, ns):
            return dict(program=program, ms=ms, pooled=answer,
                        peaks_ns={arm: [ns] * 4 for arm in comparison.CLIENTS})

        passing = row("left/build", 8, AC, 7_000_000)
        late = row("right/build", 12, TLE, 6_000_000)
        mixed = row("third/build", 8, None, 5_000_000)
        for single in (passing, late):
            self.assertEqual(study.conversion_limits([single])["plus"]["monotone_errors"], 0)
        result = study.conversion_limits([passing, late, mixed])
        for bound in result.values():
            self.assertEqual((bound["settled"], bound["excluded"]), (2, 1))
            self.assertEqual((bound["current_errors"], bound["rate_errors"], bound["monotone_errors"]),
                             (1, 1, 1))
        with self.assertRaisesRegex(Invalid, "duplicate"):
            study.conversion_limits([passing, passing])

    def test_overlaps_never_overwrite_an_earlier_case(self):
        prior = {"case": 1}
        with self.assertRaisesRegex(Invalid, "overlapping"):
            study.extend(prior, {"fresh": 3, "case": 2})
        self.assertEqual(prior, {"case": 1})


class FullReadyResults(TestCase):
    def test_all_registered_deadlines_use_the_same_clocks_and_distinct_votes(self):
        report = study.score()
        self.assertTrue(report["development_only"])
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["server"], trial_ready.SERVER)
        self.assertEqual(report["clients"], dict(installed=model.R1_CLIENT, **study.clients.CLIENTS))
        self.assertEqual(report["clients"]["base"], report["clients"]["installed"])
        self.assertEqual((report["problems"], report["cases"], report["unique_streams"]), (10, 320, 51200))
        self.assertEqual(report["sources"]["original"],
                         {k: {"wait_rusage": n} for k, n in (("native", 15360), ("repeat", 15360), ("metered", 1280))})
        self.assertEqual(report["sources"]["windows"],
                         {k: {"wait_rusage": 9600} for k in ("original", "repeat")})
        self.assertEqual((report["direct_cpus"], report["worker_cpus"]), ((4, 6), (0, 2)))
        self.assertEqual(report["direct_cost"]["overall"]["runs_per_client"], 1280)
        self.assertEqual(report["direct_cost"]["overall"]["native_runs"], 5120)
        self.assertEqual(report["direct_stability"]["problems"], 10)
        all_peaks = {}
        totals = {"original": (292, 24, 15), "windows": (155, 78, 55)}
        for key, limits in (("original", (2, 4, 8, 16, 32, 64, 128, 256)), ("windows", (12, 20, 24, 28))):
            grid = report["grids"][key]
            self.assertEqual(report["deadlines_ms"][key], limits)
            self.assertEqual(len(grid["rows"]), 40 * len(limits))
            settled, before, after = totals[key]
            correct = grid["results"]["pooled"]["submissions"]["correct_out_of_four"]
            for arm, errors in (("installed", before), ("base", before), ("plus", after)):
                self.assertEqual(list(correct[arm]), [errors, 0, 0, 0, settled - errors])
            for delta in grid["changes"].values():
                self.assertEqual(delta["submissions"]["regressed"], [])
                self.assertEqual(len(delta["corrected_timeouts"]), before - after)
                self.assertTrue(all(r["matching_inputs"] for r in delta["corrected_timeouts"]))
            self.assertEqual(grid["changes"]["base"]["input_limits"]["regressed"], [])
            lost = grid["changes"]["installed"]["input_limits"]["regressed"]
            self.assertEqual([(r["case"], r["ms"]) for r in lost],
                             [("solidtiles/gcc-rolling/128/runs", 2), ("unlinking/gcc-records/4096/local", 2)]
                             if key == "original" else [])
            for row in grid["rows"]:
                self.assertEqual(row["peaks_ns"], all_peaks.setdefault(row["program"], row["peaks_ns"]))
                self.assertIn(row["ms"], limits)
            for phase in ("original", "repeat", "pooled"):
                for unit, n in (("input_limits", 320), ("submissions", 40)):
                    counts = grid["results"][phase][unit]
                    for values in counts["correct_out_of_four"].values():
                        self.assertEqual(sum(values) + counts["excluded"], n * len(limits))
        self.assertEqual(len(all_peaks), 40)
        for arm, bound in report["combined_limits"].items():
            self.assertEqual((bound["current_errors"], bound["rate_errors"], bound["monotone_errors"]),
                             (70, 17, 6) if arm == "plus" else (102, 20, 6))
            separate = [r["conversion_limits"][arm] for r in report["grids"].values()]
            for field in ("settled", "excluded", "current_errors"):
                self.assertEqual(bound[field], sum(s[field] for s in separate))
            for field in ("monotone_errors", "rate_errors"):
                self.assertGreaterEqual(bound[field], sum(s[field] for s in separate))
