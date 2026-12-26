"""Preserve every launch and check timeouts before and after changing the paired control."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from . import trial_uniform_results as study
from collect import Invalid


class RepeatedClient(TestCase):
    def test_history_and_cost_use_the_common_clients_without_switching_servers(self):
        with patch.object(study.trial_saved_score, "score", return_value={}) as history, \
             patch.object(study.trial_native_cost, "score", return_value={}) as cost, \
             patch.object(study, "score", return_value={}) as recent, redirect_stdout(StringIO()):
            study.main(["--history"])
            study.main(["--history-cost"])
            study.main([])
            history.assert_called_once_with(source=study.clients)
            cost.assert_called_once_with(study.clients)
            recent.assert_called_once_with()
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                study.main(["--history", "--history-cost"])
            self.assertEqual(error.exception.code, 2)

    def test_submission_uses_the_peak_for_the_same_run_and_preserves_split_predictions(self):
        a, b = "first/build/a", "first/build/b"
        on_time, late = 2_000_000, 2_000_001
        old = {a: [on_time, late, on_time, on_time], b: [late, on_time, on_time, on_time]}
        new = {a: [late, on_time, on_time, on_time], b: old[b]}
        report = study.repeat(old, new, [2, 4])
        self.assertEqual(report["cases"], 2)
        self.assertEqual([v["case"] for v in report["estimates"]], [a])
        self.assertEqual(report["input_limits"], dict(cells=4, changes=[
            dict(case=a, ms=2, before=[False, True, False, False], after=[True, False, False, False])]))
        self.assertEqual(report["submissions"], dict(cells=2, changes=[
            dict(case="first/build", ms=2, before=[True, True, False, False], after=[True, False, False, False])]))

    def test_a_changed_input_can_have_identical_submission_verdicts(self):
        a, b = "first/build/a", "first/build/b"
        before = {a: [2_000_000] * 4, b: [3_000_000] * 4}
        after = {a: [2_000_001] * 4, b: before[b]}
        report = study.repeat(before, after, [2])
        self.assertEqual(len(report["input_limits"]["changes"]), 1)
        self.assertEqual(report["submissions"]["changes"], [])
        for limits in ([], [2, 2], [2.0], [0]):
            with self.assertRaises(Invalid):
                study.repeat(before, after, limits)
        with self.assertRaises(Invalid):
            study.repeat(before, {a: after[a]}, [2])

    def test_wrong_client_fails_before_loading_the_archives(self):
        with patch.dict(study.clients.CLIENTS, plus="other"), self.assertRaisesRegex(Invalid, "common clients"):
            study.earlier()


class RecordedCommonClient(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.score()

    def test_repeated_client_changes_three_votes_but_no_submission(self):
        data = self.report
        self.assertFalse(data["trusted_verdict_eligible"])
        self.assertEqual(data["authority"], "diagnostic_only")
        self.assertEqual(data["direct_cpus"], (4, 6))
        self.assertEqual(data["worker_cpus"], (0, 2))
        self.assertEqual(data["clients"], dict(installed=study.model.R1_CLIENT, **study.clients.CLIENTS))
        self.assertEqual(data["clients"]["plus"], study.previous.CLIENTS["plus"])
        self.assertEqual(data["clients"]["base"], data["clients"]["installed"])
        self.assertEqual(data["unique_streams"], 61_440)
        repeated = data["repeated_client"]
        self.assertEqual(repeated["cases"], 384)
        self.assertEqual(repeated["submissions"], dict(cells=576, changes=[]))
        self.assertEqual(len(repeated["estimates"]), 254)
        self.assertEqual(sum(a != b for r in repeated["estimates"]
                             for a, b in zip(r["before_ns"], r["after_ns"], strict=True)), 853)
        self.assertEqual(repeated["input_limits"], dict(cells=4608, changes=[
            dict(case="pricebook/rust-prepriced/131072/global", ms=4,
                 before=[False, True, False, False], after=[False] * 4),
            dict(case="rerouting/rust-inverse/65536/local", ms=4,
                 before=[True, True, True, False], after=[True, False, False, False]),
        ]))

    def test_the_same_44_new_submission_timeouts_identify_a_confirmed_late_input(self):
        arms = ("installed", "base", "plus")
        for group, cases, expected in (("overall", 384, (123, 123, 79)),
                                       ("previous", 320, (102, 102, 62)), ("new", 64, (21, 21, 17))):
            part = self.report[group]
            self.assertEqual(part["cases"], cases)
            cost = part["direct_cost"]["overall"]
            self.assertEqual((cost["native_runs"], cost["runs_per_client"]), (16 * cases, 4 * cases))
            self.assertEqual(tuple(part["combined_limits"][k]["current_errors"] for k in arms), expected)
        summary = self.report["overall"]
        bound = summary["combined_limits"]["plus"]
        self.assertEqual((bound["settled"], bound["excluded"], bound["rate_errors"], bound["monotone_errors"]),
                         (535, 41, 19, 8))
        for key, count, errors in (("original", 12, 21), ("windows", 32, 58)):
            grid = summary["grids"][key]
            base, installed = (grid["changes"][k] for k in ("base", "installed"))
            self.assertEqual(base["submissions"], installed["submissions"])
            self.assertEqual(base["corrected_timeouts"], installed["corrected_timeouts"])
            self.assertEqual(len(base["corrected_timeouts"]), count)
            self.assertTrue(all(row["matching_inputs"] for row in base["corrected_timeouts"]))
            self.assertEqual(base["submissions"]["regressed"], [])
            self.assertEqual(base["input_limits"]["regressed"], [])
            self.assertEqual({(row["case"], row["ms"]) for row in installed["input_limits"]["regressed"]},
                             {("solidtiles/gcc-rolling/128/runs", 2), ("unlinking/gcc-records/4096/local", 2)}
                             if key == "original" else set())
            totals = grid["results"]["pooled"]["submissions"]["stable_errors"]["plus"]
            self.assertEqual((totals["missed_timeouts"], totals["false_timeouts"]), (errors, 0))
            gains = self.report["new"]["grids"][key]["changes"]["base"]["corrected_timeouts"]
            self.assertEqual({r["case"] for r in gains}, {"pricebook/gcc-direct"})

    def test_historical_replay_keeps_the_same_clients_and_its_own_native_votes(self):
        old = study.trial_saved_score.score(source=study.clients)
        self.assertEqual(old["clients"], self.report["clients"])
        self.assertEqual(old["model_sha256"], self.report["model_sha256"])
        self.assertNotEqual(old["server"], self.report["server"])
        self.assertTrue(old["development_only"])
        self.assertNotIn("transfer", old)
        self.assertFalse(old["trusted_verdict_eligible"])
        self.assertEqual((old["worker_receipts"], old["native_launches"]), (8880, 106_560))
        self.assertEqual((old["direct_cost"]["cases"], old["direct_cost"]["launches"]), (2380, 25_696))
        self.assertEqual(old["direct"].keys(), set(study.clients.HISTORY))
        self.assertEqual({tuple(row["cpus"]) for row in old["direct"].values()}, {(4, 6)})
        overall = old["overall"]
        self.assertEqual((overall["problems"], overall["cases"]), (75, 2220))
        bounds = overall["submission_bounds"]["plus"]
        self.assertEqual((bounds["settled"], bounds["excluded"], bounds["current_errors"],
                          bounds["rate_errors"], bounds["monotone_errors"]), (2312, 88, 74, 60, 45))
        changes = overall["submissions"]["changes_to_plus"]
        self.assertEqual(changes["installed"], changes["base"])
        self.assertEqual(len(changes["installed"]["corrected"]), 32)
        self.assertEqual(changes["installed"]["regressed"], [])
        misses = old["timeout_inputs"]["overall"]["clients"]["plus"]["unmatched"]
        self.assertEqual({(row["program"], row["ms"]) for row in misses},
                         {("recency/gcc-columns", 16), ("recency/gcc-records", 16)})
        for k, fixes, regressions in (("installed", 94, 12), ("base", 92, 11)):
            delta = overall["input_limits"]["changes_to_plus"][k]
            self.assertEqual((len(delta["corrected"]), len(delta["regressed"])), (fixes, regressions))
