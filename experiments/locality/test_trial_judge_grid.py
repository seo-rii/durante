"""Protect single-run scoring against refitting, selected limits and hidden mixed decisions."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_judge_grid as study
from .device_votes import AC, TLE
from collect import Invalid


class JudgeGrid(TestCase):
    def test_extended_grid_keeps_the_original_clock_and_excludes_repeats(self):
        self.assertEqual(study.EXTENDED, (*study.SCHEDULES, study.worker.COMPUTE, study.worker.REUSE))
        with patch.object(study.trial_candidate.trial_projection, "fit", side_effect=AssertionError("refit")), \
             patch.object(study.trial_candidate, "collect", side_effect=AssertionError("direct client")):
            result = study.score(extended=True)
        self.assertIs(result["trusted_verdict_eligible"], False)
        self.assertEqual(result["worker_receipts"], 4 * 2220)
        self.assertEqual(result["native_launches"], 6 * 8 * 2220)
        self.assertEqual(len(result["batches"]), 75)
        self.assertEqual({k for k, v in result["batches"].items() if v in ("reuse", "compute")},
                         {"ballots", "rectsum", "recency", "subsetweights"})
        for key, problems, inputs in (("calibration", 55, 1660), ("later", 20, 560), ("overall", 75, 2220)):
            group = result[key]
            self.assertEqual((group["problems"], group["cases"]), (problems, inputs))
            for kind, total in (("submissions", 32 * problems), ("input_limits", 8 * inputs)):
                report = group[kind]
                for arm in study.CLOCKS:
                    self.assertEqual(report["excluded"] + sum(report["correct_out_of_four"][arm]), total)
            for arm in study.CLOCKS:
                self.assertEqual(group["submission_bounds"][arm]["current_errors"],
                                 group["submissions"]["correct_out_of_four"][arm][0])

    def test_equality_is_a_pass_and_a_split_is_neither_outcome(self):
        def row(answer, value):
            return dict(native=answer, limit_ms=13, peaks=dict(worker=[value, 0, value + 1, 0]))

        rows = [row(TLE, 10_000_000), row(AC, 16_900_000), row(None, 1)]
        a, b = study.bands(rows, "worker")
        self.assertEqual(a["130"], dict(n=1, correct=0, missed_timeouts=1, false_timeouts=0))
        self.assertEqual(b["130"], dict(n=1, correct=0, missed_timeouts=0, false_timeouts=1))
        self.assertEqual(a["200"]["n"], 0)
        self.assertEqual(b["200"]["n"], 0)

    def test_missing_or_repeated_observations(self):
        spec = dict(problem="task", label="gcc-x/one", case="task/gcc-x/one")
        key = spec["problem"], spec["label"]
        samples = {(*key, cpu): [(42, 0, 0, 0)] * 2 for cpu in (0, 2)}
        native = [[0, 1, 1], [0, 1, 1]]
        batch = dict(specs=[spec], finishes={key: native}, samples=samples, metered_ns={spec["case"]: 4400},
                     deadlines=(), cells={})
        with patch.object(study.trial_ranking, "build_grid"):
            with self.assertRaisesRegex(Invalid, "duplicate"):
                study.collect(dict(first=batch, second=batch))
            samples[*key, 2].pop()
            with self.assertRaisesRegex(Invalid, "installed repeat"):
                study.collect(dict(first=batch))
            native[0].pop()
            with self.assertRaisesRegex(Invalid, "native repeat"):
                study.collect(dict(first=batch))

    def test_worker_only_grid_with_both_clocks(self):
        with patch.object(study.trial_candidate.trial_projection, "fit", side_effect=AssertionError("refit")), \
             patch.object(study.trial_candidate, "collect", side_effect=AssertionError("direct client")):
            result = study.score()
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual((result["worker_receipts"], result["native_launches"]), (8368, 100416))
        self.assertEqual(len(result["batches"]), 71)
        for key, n, cases, settled, missed, false, bound in (
                ("calibration", 55, 1660, 1698, 38, 7, 32),
                ("later", 16, 432, 488, 47, 2, 20),
                ("overall", 71, 2092, 2186, 85, 9, 59)):
            group = result[key]
            self.assertEqual((group["problems"], group["cases"]), (n, cases))
            grid = group["submissions"]
            self.assertEqual(grid["excluded"] + settled, 32 * n)
            self.assertEqual(grid["correct_out_of_four"]["worker"],
                             [missed + false, 0, 0, 0, settled - missed - false])
            for first in grid["first"]["worker"]:
                self.assertEqual((first["n"], first["missed_timeouts"], first["false_timeouts"]),
                                 (settled, missed, false))
            self.assertEqual(group["submission_bounds"]["worker"]["monotone_errors"], bound)
        full = result["overall"]
        self.assertEqual(full["input_limits"]["correct_out_of_four"]["worker"], [343, 1, 0, 1, 15902])
        self.assertEqual(full["timings"]["worker"]["within"]["130"], 1537)
        self.assertEqual(full["submissions"]["correct_out_of_four"]["raw"][0], 152)
        self.assertEqual(full["submissions"]["stable_errors"]["worker"]["problems"], 43)
        self.assertEqual((full["native_cpu_ns"], full["installed_cpu_ns"]), (148704753000, 897735223000))
        for bands in full["submission_bands"]["worker"]:
            self.assertEqual(bands["200"], dict(n=1718, correct=1707, missed_timeouts=11, false_timeouts=0))
