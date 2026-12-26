"""Keep direct cost runs separate from worker votes on both guarded lookup grids."""
from unittest import TestCase

from . import (default_model as model, trial_checked_results, trial_checked_windows, trial_ids_steps,
               trial_join_pairs, trial_join_windows, trial_owner_span, trial_owner_windows, trial_ready,
               trial_reload_results)
from .device_votes import TLE
from collect import Invalid


class CheckedResults(TestCase):
    def test_other_archives_and_worker_cpus_are_rejected(self):
        for study in (trial_checked_results, trial_reload_results):
            for key in ("routing-sum", "owner-span-native", "ids-steps-native", "checked-windows",
                        "join-pairs-native", "join-windows"):
                with self.assertRaises(Invalid):
                    study.score(key)
            for key in study.REGISTRATIONS:
                for cpu in (0, 2):
                    with self.assertRaises(Invalid):
                        study.clients.read(key, cpu)

    def check_schedule(self, study, key, registration, plan, *, development):
        report = study.score(key)
        self.assertEqual(report["group"], key)
        self.assertIs(report["development_only"], development)
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["server"], trial_ready.SERVER)
        self.assertEqual(report["model_sha256"], model.FROZEN_SHA256)
        self.assertEqual(report["installed"], model.R1_CLIENT)
        self.assertEqual(report["clients"], study.clients.CLIENTS)
        self.assertEqual(report["clients"]["base"], study.clients.previous.CLIENTS["plus"])
        self.assertEqual(report["requests"], plan.REQUESTS_SHA256)
        self.assertEqual(report["unique_streams"], 10240)
        regular, middle = report["original"], report["windows"]
        direct = regular["direct"]
        self.assertEqual(tuple(regular["worker_cpus"]), (0, 2))
        self.assertEqual(tuple(direct["cpus"]), (4, 6))
        self.assertEqual(tuple(direct["cost"]["by_cpu"]), (4, 6))
        self.assertEqual(direct["launches"], 1536)
        self.assertEqual(direct["clients"], report["clients"])
        self.assertEqual(direct["registration"], registration.DIRECT)
        self.assertEqual(regular["requests"], registration.BATCH.registration)
        self.assertEqual(middle["prior_streams"], regular["unique_streams"])
        times = regular["times_ns"]
        self.assertEqual(set(times), {case["name"] for case in registration.cases()})
        programs = {name.rsplit("/", 2)[0] for name in times}
        for grid, limits in ((regular["replay"], registration.BATCH.deadlines), (middle, plan.DEADLINES[:-1])):
            self.assertCountEqual([(r["program"], r["ms"]) for r in grid["rows"]],
                                  [(program, ms) for program in programs for ms in limits])
            for row in grid["rows"]:
                inputs = [t for name, t in times.items() if name.startswith(row["program"] + "/")]
                for arm in ("installed", "base", "plus"):
                    peaks = [max(t[arm][i] for t in inputs) for i in range(4)]
                    self.assertEqual(row["peaks_ns"][arm], peaks)
        return report

    def test_development_corrections_share_one_confirmed_late_input(self):
        report = self.check_schedule(trial_checked_results, "owner-span", trial_owner_span, trial_owner_windows,
                                     development=True)
        self.check_late_input(report, "lastowner/rust-direct", (32,))

    def test_reloaded_client_changes_five_limits_on_the_same_development_input(self):
        report = self.check_schedule(trial_reload_results, "ids-steps", trial_ids_steps, trial_checked_windows,
                                     development=True)
        self.check_late_input(report, "recentids/rust-direct", (16, 32))

    def check_late_input(self, report, program, regular_limits):
        late = program + "/2097152/uniform"
        for label, grid, limits in (("regular", report["original"]["replay"], regular_limits),
                                    ("windows", report["windows"], (20, 24, 28))):
            expected = [dict(case=program, ms=ms, native=TLE) for ms in limits]
            self.assertCountEqual(report["changes"][label]["corrected_timeouts"],
                                  [dict(**change, matching_inputs=[late]) for change in expected])
            for phase in ("original", "repeat", "pooled"):
                result = grid["results"][phase]
                submissions = result["submissions"]["changes_to_plus"]["base"]
                inputs = result["input_limits"]["changes_to_plus"]["base"]
                self.assertEqual(submissions["regressed"], [])
                self.assertEqual(inputs["regressed"], [])
                self.assertCountEqual(submissions["corrected"], expected)
                for ms in limits:
                    self.assertIn(dict(case=late, ms=ms, native=TLE), inputs["corrected"])

    def test_independent_schedule_retains_the_indexed_corrections_only(self):
        report = self.check_schedule(trial_checked_results, "ids-steps", trial_ids_steps, trial_checked_windows,
                                     development=False)
        self.check_unchanged_decisions(report, "recentids/gcc-direct", ((456, 55), (26, 9)), ((239, 32), (38, 19)))

    def test_reloading_the_base_does_not_change_decisions_on_the_new_pair(self):
        report = self.check_schedule(trial_reload_results, "join-pairs", trial_join_pairs, trial_join_windows,
                                     development=False)
        self.check_unchanged_decisions(report, "batchjoin/gcc-direct", ((483, 60), (16, 5)), ((239, 32), (24, 19)))
        limits = (*trial_join_pairs.BATCH.deadlines, *trial_join_windows.DEADLINES[:-1])
        for values in report["original"]["times_ns"].values():
            for ms in limits:
                self.assertEqual([ns > ms * 1_000_000 for ns in values["base"]],
                                 [ns > ms * 1_000_000 for ns in values["plus"]])

    def check_unchanged_decisions(self, report, program, original, windows):
        for grid, limits, settled, misses in (
                (report["original"]["replay"], (32,), *original),
                (report["windows"], (20, 24, 28), *windows)):
            for unit, n, errors in zip(("input_limits", "submissions"), settled, misses, strict=True):
                pooled = grid["results"]["pooled"][unit]
                self.assertEqual(pooled["correct_out_of_four"]["plus"], [errors, 0, 0, 0, n - errors])
                self.assertEqual(pooled["stable_errors"]["plus"]["false_timeouts"], 0)
                for phase in ("original", "repeat", "pooled"):
                    counts = grid["results"][phase][unit]
                    self.assertEqual(counts["changes_to_plus"]["base"], dict(corrected=[], regressed=[]))
                    self.assertEqual(counts["correct_out_of_four"]["base"], counts["correct_out_of_four"]["plus"])
            vs_installed = grid["results"]["pooled"]["submissions"]["changes_to_plus"]["installed"]
            self.assertEqual(vs_installed["regressed"], [])
            self.assertCountEqual(vs_installed["corrected"], [dict(case=program, ms=ms, native=TLE) for ms in limits])
            late = program + "/2097152/uniform"
            for row in grid["rows"]:
                if row["program"] == program and row["ms"] in limits:
                    self.assertIn(late, row["timeouts"])
                    self.assertGreater(min(report["original"]["times_ns"][late]["plus"]), row["ms"] * 1_000_000)
