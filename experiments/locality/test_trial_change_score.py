"""Check the frozen correction on identical worker inputs and the original CPU orders."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_change_score as study
from collect import Invalid


class Reprice(TestCase):
    def test_adjustment_requires_four_original_readings_in_order(self):
        rows = [dict(case="p", n=i) for i in (1, 2, 3, 4)]
        with patch.object(study.model, "features", side_effect=lambda row: row), \
             patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["n"]), \
             patch.object(study.worker_clock, "WORKER", side_effect=lambda n, *_: n), \
             patch.object(study.change_pressure, "project", side_effect=lambda n, *_: n + 4):
            original = {"p": [1, 2, 3, 4]}
            self.assertEqual(study.adjusted([{"case": "excluded"}, *rows], original, {}),
                             {"p": [5, 6, 7, 8]})
            for bad in (rows[:-1], rows[::-1], rows + rows[:1]):
                with self.subTest(bad=bad), self.assertRaises(Invalid):
                    study.adjusted(bad, original, {})
            with self.assertRaises(Invalid):
                study.adjusted(rows, dict(original, missing=[1] * 4), {})

    def test_panel_cost_cannot_mix_client_or_cpu_identities(self):
        panel = study.fresh.PANEL
        for ids in ({1: {}}, {2: {}, 1: {}}, {0: {}, 2: {}}):
            with self.subTest(orders=ids), self.assertRaisesRegex(Invalid, "CPU order"):
                study.candidate.compare_panel({}, panel, [], ids, {})


class Matched(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(study.candidate.trial_projection, "fit", side_effect=AssertionError("recalibration")):
            cls.report = study.score()

    def test_all_cases_but_separate_denominators(self):
        self.assertFalse(self.report["trusted_verdict_eligible"])
        self.assertEqual(self.report["authority"], "diagnostic_only")
        self.assertEqual(self.report["native_launches"], 1924 * 8 * 6)
        rows = self.report["cohorts"]
        self.assertEqual({k: v["cases"] for k, v in rows.items()},
                         dict(history=1660, unseen=72, prospective=72, branches=24, xornearest=24, changes=72))
        self.assertEqual(set(self.report["new_problems"]), {"roomkeys", "linehaul", "suffixorder"})
        for result in rows.values():
            self.assertEqual(result["methods"]["pairs"] * 2, result["cases"])
            for arm, effect in result["adjustments"].items():
                self.assertEqual(effect["timings"]["public"], result["timings"][arm])
                self.assertEqual(effect["methods"]["clients"]["public"], result["methods"]["clients"][arm])
                for key in ("input_limits", "submissions"):
                    self.assertEqual(effect[key]["first"]["public"], result[key]["first"][arm])
                    self.assertEqual(effect[key]["excluded"], result[key]["excluded"])
                    self.assertEqual(effect[key]["first"]["native"], result[key]["first"]["native"])
            self.assertEqual(result["cost"]["runs_per_client"], result["cases"] * 4)

    def test_new_problem_has_one_reproducible_change_at_32_ms(self):
        cohort = self.report["cohorts"]["changes"]
        self.assertEqual(cohort["cost"]["native_cpu_ns"], 3_421_157_000)
        self.assertEqual(cohort["problems"], 3)
        self.assertEqual(cohort["methods"]["clear"], 18)
        for arm in ("installed", "plus"):
            effect = cohort["adjustments"][arm]
            self.assertEqual(effect["methods"]["clients"]["adjusted"]["correct"], 18)
            for key, case, settled, split, errors in (
                ("input_limits", "linehaul/gcc-sorted/262144/wide", 560, 16, 15),
                ("submissions", "linehaul/gcc-sorted", 93, 3, 7),
            ):
                result = effect[key]
                self.assertEqual(result["excluded"], split)
                self.assertEqual(result["changes_to_adjusted"]["public"], dict(
                    corrected=[dict(case=case, ms=32, native="Time Limit Exceeded")], regressed=[]))
                for clock, wrong in (("public", errors), ("adjusted", errors - 1)):
                    self.assertEqual(result["correct_out_of_four"][clock], [wrong, 0, 0, 0, settled - wrong])
            adjusted = effect["timings"]["adjusted"]
            self.assertEqual(adjusted["within"]["130"], 58 if arm == "installed" else 59)
            self.assertGreater(adjusted["worst"], 2.4)

    def test_known_cases_are_not_treated_as_fresh(self):
        for key, original, corrected in (("history", 196, 186), ("unseen", 13, 11),
                                          ("prospective", 9, 9), ("branches", 4, 4), ("xornearest", 5, 5)):
            adjusted = self.report["cohorts"][key]["adjustments"]["plus"]
            counts = adjusted["input_limits"]["correct_out_of_four"]
            self.assertEqual((counts["public"][0], counts["adjusted"][0]), (original, corrected))
