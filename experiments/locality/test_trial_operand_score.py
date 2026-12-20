"""Distinguish effects on the development problems from performance on the two fresh tasks."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_operand_score as study, trial_operands as direct, trial_update_score as previous
from collect import Invalid


class IntegerOperands(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(previous.candidate.trial_projection, "fit", side_effect=AssertionError("refit")), \
             patch.object(previous.entry, "historical_groups", side_effect=AssertionError("wrong controls")):
            cls.report = study.score()

    def test_only_the_new_tasks_are_transfer_evidence(self):
        self.assertEqual(self.report["authority"], "diagnostic_only")
        self.assertFalse(self.report["trusted_verdict_eligible"])
        self.assertEqual((self.report["native_launches"], self.report["worker_receipts"]), (8064, 672))
        self.assertEqual(set(self.report["new_problems"]), {"drift", "coverage"})
        self.assertEqual(self.report["requests"], study.worker.OPERAND_SET.registration)
        sizes = {"keyslots": 40, "updates": 64, "operands": 64}
        self.assertEqual(self.report["panels"].keys(), sizes.keys())
        for key, panel in self.report["panels"].items():
            self.assertEqual(panel["direct"]["clients"], direct.CLIENTS)
            self.assertEqual(panel["direct"]["cpus"], (1, 3))
            self.assertEqual(panel["direct"]["launches"], 24 * sizes[key])
            self.assertEqual(len(panel["times_ns"]), sizes[key])
            self.assertEqual(panel["summary"]["cases"], sizes[key])
        with patch.object(previous.candidate, "acquire", return_value=({"updates": {}}, {}, {})), \
             self.assertRaisesRegex(Invalid, "controls"):
            study.score()

    def test_corrected_submissions_hide_false_timeouts_on_individual_inputs(self):
        panel = self.report["panels"]["updates"]
        summary = panel["summary"]
        effects = summary["input_limits"]["changes_to_plus"]["base"]
        self.assertEqual((len(effects["corrected"]), len(effects["regressed"])), (17, 5))
        self.assertEqual(summary["input_limits"]["stable_errors"]["plus"]["false_timeouts"], 5)
        self.assertEqual(summary["submissions"]["correct_out_of_four"]["base"], [9, 0, 0, 0, 49])
        self.assertEqual(summary["submissions"]["correct_out_of_four"]["plus"], [3, 0, 0, 0, 55])
        self.assertEqual(summary["timings"]["plus"]["within"]["130"], 47)
        local, random = (panel["times_ns"]["rainfall/rust-split/1048576/" + k] for k in ("cyclic", "random"))
        self.assertLessEqual(max(random["base"]), 16_000_000)
        self.assertGreater(min(random["plus"]), 16_000_000)
        self.assertLessEqual(max(local["plus"]), 16_000_000)
        slots = self.report["panels"]["keyslots"]["summary"]
        self.assertEqual(slots["submissions"]["correct_out_of_four"]["plus"], [0, 0, 0, 0, 31])

    def test_fresh_submission_and_input_misses_remain_visible(self):
        for task, missed, mixed, within in (("drift", 7, 3, 19), ("coverage", 1, 2, 21)):
            summary = self.report["new_problems"][task]
            self.assertEqual(summary["submissions"]["excluded"], mixed)
            for arm in ("installed", "base", "plus"):
                self.assertEqual(summary["timings"][arm]["within"]["130"], within)
                self.assertEqual(summary["submissions"]["correct_out_of_four"][arm],
                                 [missed, 0, 0, 0, 32 - missed - mixed])
        fresh = self.report["panels"]["operands"]["summary"]
        self.assertEqual(fresh["input_limits"]["correct_out_of_four"]["plus"], [25, 0, 0, 0, 476])
        self.assertEqual(fresh["input_limits"]["excluded"], 11)
        for field in ("input_limits", "submissions"):
            self.assertEqual(fresh[field]["changes_to_plus"]["base"], dict(corrected=[], regressed=[]))

    def test_recheck_all_previous_inputs_and_both_selected_limit_runs(self):
        with patch.object(previous.candidate.trial_projection, "fit", side_effect=AssertionError("refit")):
            history = study.history()
        self.assertEqual(history["clients"], dict(installed=self.report["installed"], **direct.CLIENTS))
        self.assertFalse(history["trusted_verdict_eligible"])
        self.assertEqual((history["worker_receipts"], history["native_launches"]), (7696, 92352))
        cost = history["direct_cost"]
        self.assertEqual((cost["cases"], cost["launches"]), (2084, 18592))
        self.assertEqual(cost["metered_cpu_ns"], dict(base=892648030000, plus=892899676000))
        original = history["original"]
        unchanged = dict(corrected=[], regressed=[])
        for key, wrong, right in (("paired", 55, 1831), ("branches", 2, 27),
                                 ("xornearest", 1, 29), ("changes", 7, 86)):
            for arm in ("base", "plus"):
                self.assertEqual(original[key]["submissions"]["correct_out_of_four"][arm], [wrong, 0, 0, 0, right])
            for field in ("input_limits", "submissions"):
                self.assertEqual(original[key][field]["changes_to_plus"]["base"], unchanged)
        nearest = original["xornearest"]["input_limits"]["correct_out_of_four"]
        self.assertEqual(nearest["base"], [4, 1, 0, 0, 179])
        self.assertEqual(nearest["plus"], [5, 0, 0, 0, 179])
        selected = history["selected"]
        self.assertEqual((selected["inputs"], selected["native_launches"]), (1408, 53136))
        for key, wrong, right in (("first", 73, 23), ("repeat", 73, 20), ("pooled", 67, 16)):
            runs = selected[key]["predictions"]
            self.assertEqual(runs["targeted"]["correct_out_of_four"]["plus"], [wrong, 0, 0, 0, right])
            self.assertEqual(runs["controls"]["correct_out_of_four"]["plus"], [0, 0, 0, 0, 192])
            for scores in runs.values():
                self.assertEqual(scores["changes_to_plus"]["base"], unchanged)
