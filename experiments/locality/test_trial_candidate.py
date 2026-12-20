"""Compare first predictions, stable changes and whole submissions on fixed worker inputs."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch

from . import trial_candidate as study, trial_final_rows, trial_origins, trial_rows, trial_run


class Candidate(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(study.trial_projection, "history", side_effect=AssertionError("unrelated replay")), \
             patch.object(study.trial_projection, "fit", side_effect=AssertionError("recalibration")):
            cls.report = study.score()
        cls.cohorts = cls.report["cohorts"]

    def test_same_clock_and_separate_archives(self):
        report = self.report
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["clients"], dict(installed=study.model.R1_CLIENT, base=trial_rows.CLIENTS["base"],
                                                 plus=trial_run.BACKPORT_LOOP_ROWS))
        self.assertEqual(report["clock"], study.worker_clock.WORKER._asdict())
        self.assertEqual(report["model_sha256"], study.model.FROZEN_SHA256)
        self.assertEqual(report["server"], study.trial_v15r1.SERVER)
        self.assertEqual(report["worker_cpus"], (0, 2))
        self.assertEqual(report["diagnostic_cpus"], dict(paired=(0, 3), branches=(1, 2)))
        self.assertEqual({k: v["cases"] for k, v in self.cohorts.items()},
                         dict(history=1660, prospective=72, unseen=72, combined=1804, branches=24))
        self.assertEqual(report["additional"]["cases"], 206)
        # Branches have both a worker mean and a separate local median.
        self.assertEqual(report["additional"]["panels"]["branches"]["plus"]["within"]["130"], 13)
        self.assertEqual(self.cohorts["branches"]["timings"]["plus"]["within"]["130"], 17)
        self.assertEqual(report["native_launches"], 1828 * 8 * 6)
        cost = report["installed_cost"]
        self.assertEqual(cost["receipts"], 1828 * 4)
        self.assertEqual(cost["metered_cpu_ns"], 803_538_847_000)
        acq = cost["acquisition"]
        self.assertEqual(acq["completed"], 1828 * 2)
        self.assertEqual(acq["both_ns"], cost["metered_cpu_ns"])
        self.assertEqual(acq["native_total_x2_ns"], 134_891_214_000)
        self.assertEqual(acq["mean_over_native"], acq["both_ns"] / acq["native_total_x2_ns"])

    def test_same_deadlines_and_submission_denominators(self):
        pooled = self.cohorts["combined"]
        for metric, total, missed, false in (("input_limits", 51, 94, 127), ("submissions", 33, 48, 9)):
            stable = pooled[metric]["stable_errors"]["installed"]
            self.assertEqual((stable["problems"], stable["missed_timeouts"], stable["false_timeouts"]),
                             (total, missed, false))
            self.assertEqual(len(stable["by_problem"]), total)
        for metric, count, split, native, installed in (
                ("input_limits", 14014, 418, [13946, 13938], [13792, 13793]),
                ("submissions", 1886, 66, [1873, 1869], [1829, 1829])):
            results = pooled[metric]
            self.assertEqual(results["excluded"], split)
            first = results["first"]
            self.assertEqual([r["correct"] for r in first["native"]], native)
            self.assertEqual([r["correct"] for r in first["installed"]], installed)
            for arm, pair in first.items():
                for cpu, row in enumerate(pair):
                    self.assertEqual(row["n"], count)
                    for field, value in row.items():
                        self.assertEqual(value, sum(self.cohorts[k][metric]["first"][arm][cpu][field]
                                                    for k in ("history", "prospective", "unseen")))
            for bins in results["correct_out_of_four"].values():
                self.assertEqual(sum(bins), count)

    def test_acquisition_cost_excludes_inputs_without_worker_packets_and_local_native_controls(self):
        batches = {**study.entry.phase_summary.HISTORY, **study.trial_prospective.BATCHES}
        packet_names = {s["case"] for batch in batches.values() for s in study.entry.trial_limits.registered(batch)}
        self.assertEqual(len(packet_names), 1804)
        for cohort, key, worker, native in (("combined", "paired", 795_250_680_000, 133_764_629_000),
                                             ("branches", "branches", 8_288_167_000, 1_126_585_000)):
            totals = Counter(installed=worker)
            cost = self.cohorts[cohort]["cost"]
            counts = Counter()
            for cpu in trial_final_rows.PANELS[key].cpus:
                for row in trial_final_rows.read(key, cpu)["rows"]:
                    if row["arm"] == "native" or (key == "paired" and row["case"] not in packet_names):
                        continue
                    totals[row["arm"]] += row["cpu_ns"]
                    counts[row["arm"]] += 1
            self.assertEqual(counts, dict.fromkeys(("base", "plus"), 4 * self.cohorts[cohort]["cases"]))
            self.assertEqual(cost["runs_per_client"], counts["plus"])
            self.assertEqual(cost["native_cpu_ns"], native)
            self.assertEqual(cost["metered_cpu_ns"], totals)
            self.assertEqual(cost["mean_over_native"], {k: v / native for k, v in totals.items()})
        for arm in study.CLIENTS:
            self.assertEqual(self.cohorts["combined"]["cost"]["metered_cpu_ns"][arm],
                             sum(self.cohorts[k]["cost"]["metered_cpu_ns"][arm]
                                 for k in ("history", "prospective", "unseen")))

    def test_direct_predictions_match_the_independent_two_client_replay(self):
        direct = trial_origins.score(panel=trial_final_rows.PANELS["paired"],
                                     reader=lambda cpu: trial_final_rows.read("paired", cpu))
        pooled = self.cohorts["combined"]
        limits = pooled["input_limits"]
        for arm in ("base", "plus"):
            self.assertEqual(pooled["timings"][arm],
                             dict(direct["timing"]["arms"][arm], worst_case=direct["timing"]["worst"][arm]))
            self.assertEqual(limits["first"][arm], [direct["cpus"][cpu]["decisions"][arm] for cpu in (0, 3)])
        grid = direct["repeats"]["correct_counts"]
        self.assertEqual(limits["correct_out_of_four"]["base"], list(map(sum, grid)))
        self.assertEqual(limits["correct_out_of_four"]["plus"], list(map(sum, zip(*grid, strict=True))))
        for outcome, changes in limits["changes_to_plus"]["base"].items():
            self.assertEqual(len(changes), direct["repeats"][outcome])

    def test_branch_layout_has_three_stable_timeout_corrections(self):
        data = self.cohorts["branches"]
        builds = {"gcc-breadth", "gcc-preorder", "rust-breadth"}
        for metric, count, before, after in (("input_limits", 185, 178, 181), ("submissions", 29, 24, 27)):
            result = data[metric]
            for arm in ("installed", "base", "plus"):
                hits = after if arm == "plus" else before
                self.assertEqual(result["correct_out_of_four"][arm], [count - hits, 0, 0, 0, hits])
            for changes in result["changes_to_plus"].values():
                self.assertEqual(changes["regressed"], [])
                suffix = "/19/global" if metric == "input_limits" else ""
                self.assertEqual(changes["corrected"], [
                    dict(case=f"branch-layout/{b}{suffix}", ms=16, native=study.entry.votes.TLE)
                    for b in sorted(builds)])
