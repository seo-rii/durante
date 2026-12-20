"""The second native recording must use the same inputs and independent receipts."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_report_results as study
from .device_votes import AC, TLE
from collect import Invalid


class ReportResults(TestCase):
    def test_a_reversed_or_mixed_vote_cannot_confirm_a_conflict(self):
        names = left, right = ("p/gcc-split/a", "p/gcc-split/b")
        full = {n: ['{"instructions":4}'] * 4 for n in names}

        def recording(a, b):
            cells = {(n, 8): {"cpu0": [AC, v, v], "cpu2": [TLE, v, v]} for n, v in zip(names, (a, b))}
            return cells, {n: [10] * 4 for n in names}

        first = recording(AC, TLE)
        with patch.object(study.study, "verify"):
            def errors(second):
                return study.compare(full, first, second)["results"]["pooled"]["constant_inputs"]["deadline_errors"]

            self.assertEqual(errors(recording(AC, TLE)), 1)
            self.assertEqual(errors(recording(TLE, AC)), 0)
            changed = recording(AC, TLE)
            changed[0][right, 8]["cpu0"][-1] = AC
            self.assertEqual(errors(changed), 0)
            del changed[0][left, 8]
            with self.assertRaisesRegex(Invalid, "grids"):
                errors(changed)

    def test_reject_wrong_cpu_and_duplicate_receipts(self):
        for cpu in (True, False, 1, 2.0):
            with self.subTest(cpu=cpu), self.assertRaises(Invalid):
                study.read(cpu)
        specs = study.study.recheck.registered(dict(grids=study.study.GRIDS))
        captures = [study.read(cpu) for cpu in (0, 2)]
        duplicate = captures[0]["rows"][0]["trials"][0]["receipt"]["sse_sha256"]
        with self.assertRaisesRegex(Invalid, "reused crossover response"):
            study.windows.receipts(specs, captures, seen={duplicate})

    def test_all_targets_and_controls_use_the_frozen_installed_readings(self):
        report = study.score()
        self.assertIs(report["trusted_verdict_eligible"], False)
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual((report["cases"], report["native_launches"], report["worker_receipts"]), (88, 1056, 352))
        self.assertEqual(report["grids"], {"fractions": [4, 256], "keyslots": [16, 256]})
        self.assertEqual(len(report["targets"]), 9)
        self.assertEqual(report["control_change"]["inputs"], 88)
        for row in report["targets"]:
            self.assertIn(row["original"], (AC, TLE))
            expected = row["original"] if row["original"] == row["repeat"] else None
            self.assertEqual(row["pooled"], expected)
        self.assertEqual(report["results"].keys(), {"original", "repeat", "pooled"})
        for results in report["results"].values():
            self.assertEqual(results["excluded"] + results["first"]["cpu0"]["observations"], 176)
            self.assertEqual(results["all_runs"]["observations"], 4 * (176 - results["excluded"]))
        original = report["results"]["original"]
        self.assertEqual(original["all_runs"]["deadline_errors"], 13)
        self.assertEqual(original["constant_inputs"]["deadline_errors"], 1)
        for key, excluded, groups, errors in (("original", 7, 7, 13), ("repeat", 7, 5, 13), ("pooled", 19, 1, 4)):
            results = report["results"][key]
            self.assertEqual(results["excluded"], excluded)
            self.assertEqual(len(results["all_runs"]["conflicts"]), groups)
            self.assertEqual(results["all_runs"]["deadline_errors"], errors)
        pooled = report["results"]["pooled"]
        self.assertEqual(pooled["constant_inputs"]["deadline_errors"], 1)
        only, = pooled["all_runs"]["conflicts"]
        self.assertEqual(only["ms"], 16)
        self.assertEqual(only["passed"], {"keyslots/gcc-split/32768/dense": 4})
        self.assertEqual(only["timed_out"], {"keyslots/gcc-split/32768/spread": 4})
        by_name = {r["case"]: r for r in report["targets"]}
        near = by_name["fractions/clang-divide/1440/near/ordered"]
        self.assertEqual((near["original"], near["repeat"], near["pooled"]), (TLE, AC, None))
