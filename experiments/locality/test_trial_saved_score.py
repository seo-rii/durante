"""Keep development, transfer, repeated votes and acquisition costs separate."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_saved_score as study
from .device_votes import AC, TLE
from collect import Invalid


class ProblemCosts(TestCase):
    def test_history_requires_the_same_nine_schedules_and_client_pair(self):
        source = study.study
        panels = {k: dict(clients=source.CLIENTS, registration=p.registration)
                  for k, p in source.PANELS.items()}
        for wrong in ({"extra": panels["paired"]}, {"paired": dict(panels["paired"], clients={})},
                      {"paired": panels["reuse"]}):
            with patch.object(study.history, "collect", return_value=({}, {}, panels | wrong)), \
                 self.assertRaisesRegex(Invalid, "different historical comparison"):
                study.score()

    def test_keep_all_builds_of_a_problem_in_each_draw(self):
        times = dict(base={"p/gcc": 1, "p/rust": 9, "q/gcc": 10}, plus={"p/rust": 1, "p/gcc": 4, "q/gcc": 15})
        self.assertEqual(study.cost_by_problem(times), dict(
            cases=3, problems=2, faster_problems=1, ratio=1, median_problem_ratio=1, interval=[0.5, 1.5]))
        for wrong in ({}, {"p/gcc": 1}, times["base"] | {"p/rust": True}, times["base"] | {"q/gcc": 0}):
            with self.subTest(plus=wrong), self.assertRaises(Invalid):
                study.cost_by_problem(dict(times, plus=wrong))


class SavedReplay(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(study.history.candidate.trial_projection, "fit", side_effect=AssertionError("refit")), \
             patch.object(study.history.change, "adjusted", side_effect=AssertionError("changed prices")):
            cls.report = study.score()

    def test_one_fixed_client_and_all_metered_runs(self):
        report = self.report
        self.assertIs(report["trusted_verdict_eligible"], False)
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["checks"], dict(previous_cases=2498, cases=64, binaries=8, inputs=16))
        self.assertEqual(report["clients"], dict(installed=study.model.R1_CLIENT, **study.study.CLIENTS))
        self.assertEqual(report["direct"].keys(), study.study.PANELS.keys())
        self.assertEqual(report["worker_receipts"], 4 * 2220)
        self.assertEqual(report["native_launches"], 6 * 8 * 2220)
        self.assertEqual((report["direct_cost"]["cases"], report["direct_cost"]["launches"]), (2380, 25696))
        stability = report["direct_stability"]
        self.assertEqual(stability["cases"], 2380)
        self.assertEqual(stability["ratio"], report["direct_cost"]["ratio"])
        self.assertEqual((stability["faster_problems"], stability["problems"]), (46, 78))
        self.assertLess(stability["ratio"], 1)
        self.assertLess(stability["interval"][0], 1)
        self.assertGreater(stability["interval"][1], 1)
        for key, panel in report["direct"].items():
            self.assertEqual(panel["clients"], study.study.CLIENTS)
            self.assertEqual(panel["registration"], study.study.PANELS[key].registration)
            for arm, total in panel["cost"]["combined"]["total"].items():
                matched = report["original"][key]["cost"]["metered_cpu_ns"][arm]
                if key == "paired":
                    self.assertGreater(total["cpu_ns"], matched)
                else:
                    self.assertEqual(total["cpu_ns"], matched)

    def test_all_original_limits_once_per_input_and_build(self):
        report = self.report
        for key, problems, cases in (("earlier", 71, 2092), ("development", 73, 2156),
                                     ("transfer", 2, 64), ("overall", 75, 2220)):
            group = report[key]
            self.assertEqual((group["problems"], group["cases"]), (problems, cases))
            self.assertEqual(group["cost"]["runs_per_client"], cases * 4)
            for arm in study.comparison.CLIENTS:
                for unit, total in (("input_limits", 8 * cases), ("submissions", 32 * problems)):
                    stats = group[unit]
                    self.assertEqual(stats["excluded"] + sum(stats["correct_out_of_four"][arm]), total)
                bounds = group["submission_bounds"][arm]
                self.assertEqual(bounds["current_errors"], group["submissions"]["correct_out_of_four"][arm][0])
                self.assertLessEqual(bounds["monotone_errors"], bounds["rate_errors"])
        for unit in ("submissions", "input_limits"):
            for arm in study.comparison.CLIENTS:
                old, development, fresh, all_rows = (report[k][unit]["correct_out_of_four"][arm]
                                                     for k in ("earlier", "development", "transfer", "overall"))
                compute = report["original"]["compute"][unit]["correct_out_of_four"][arm]
                self.assertEqual(development, [a + b for a, b in zip(old, compute, strict=True)])
                self.assertEqual(all_rows, [a + b for a, b in zip(development, fresh, strict=True)])
        self.assertEqual({k: v["cases"] for k, v in report["problems"].items()},
                         dict(ballots=32, rectsum=32, recency=32, subsetweights=32))
        self.assertEqual(report["overall"]["submissions"]["correct_out_of_four"]["installed"],
                         [106, 0, 0, 0, 2206])
        self.assertEqual(report["overall"]["submission_bounds"]["installed"]["monotone_errors"], 66)
        self.assertEqual(report["overall"]["timings"]["installed"]["within"]["130"], 1617)

    def test_only_ballots_changed_settled_submission_verdicts(self):
        for key, settled, before, after in (("earlier", 2186, 72, 72), ("development", 2248, 79, 74),
                                            ("overall", 2312, 84, 79)):
            stats = self.report[key]["submissions"]
            self.assertEqual(stats["correct_out_of_four"]["base"], [before, 0, 0, 0, settled - before])
            self.assertEqual(stats["correct_out_of_four"]["plus"], [after, 0, 0, 0, settled - after])
            changes = stats["changes_to_plus"]["base"]
            self.assertEqual(changes["regressed"], [])
            self.assertEqual(len(changes["corrected"]), before - after)
            self.assertTrue(all(r["case"].startswith("ballots/") and r["native"] == TLE
                                for r in changes["corrected"]))
        overall = self.report["overall"]
        self.assertEqual(overall["submissions"]["first"]["plus"],
                         [dict(n=2312, correct=2233, missed_timeouts=69, false_timeouts=10)] * 2)
        self.assertEqual(overall["submissions"]["changes_to_plus"]["installed"]["regressed"], [])
        bounds = overall["submission_bounds"]["plus"]
        self.assertEqual((bounds["rate_errors"], bounds["monotone_errors"]), (64, 49))
        self.assertEqual([p["200"]["missed_timeouts"] for p in overall["submission_bands"]["plus"]], [2, 2])

    def test_split_estimates_do_not_count_as_unanimous_corrections_or_regressions(self):
        earlier = self.report["earlier"]["input_limits"]
        self.assertEqual(earlier["changes_to_plus"]["base"], dict(corrected=[], regressed=[]))
        self.assertEqual(earlier["correct_out_of_four"]["base"], [282, 2, 1, 2, 15960])
        self.assertEqual(earlier["correct_out_of_four"]["plus"], [283, 1, 1, 1, 15961])
        inputs = self.report["overall"]["input_limits"]
        self.assertEqual(inputs["excluded"], 513)
        self.assertEqual(inputs["correct_out_of_four"]["plus"], [316, 1, 1, 1, 16928])
        self.assertEqual(inputs["changes_to_plus"]["base"],
                         self.report["original"]["compute"]["input_limits"]["changes_to_plus"]["base"])
        installed = inputs["changes_to_plus"]["installed"]
        self.assertEqual((len(installed["corrected"]), len(installed["regressed"])), (82, 11))
        self.assertTrue(all(row["native"] == AC for row in installed["regressed"]))

    def test_check_what_triggered_the_timeout_on_each_pass(self):
        inputs = self.report["timeout_inputs"]["overall"]
        self.assertEqual(inputs["submission_timeouts"], 896)
        clients = inputs["clients"]
        self.assertEqual(clients["plus"], dict(
            runs=[dict(missed=69, confirmed=827, mixed_only=0, passing_only=0)] * 4, unmatched=[]))
        self.assertEqual(clients["base"]["unmatched"], [dict(
            program="drift/gcc-cartesian", ms=16, timeouts=["drift/gcc-cartesian/1048576/random"],
            predictions=[dict(run=0, mixed=["drift/gcc-cartesian/1048576/local"], passed=[])])])

    def test_ballots_gain_and_one_false_timeout_on_a_passing_input(self):
        group = self.report["original"]["compute"]
        self.assertEqual([group["timings"][arm]["within"]["130"] for arm in ("installed", "base", "plus")],
                         [43, 42, 54])
        replay = self.report["repeats"]["compute"]
        for phase, before, after, settled, fixed in (("original", 7, 2, 62, 12), ("repeat", 7, 1, 60, 14),
                                                    ("pooled", 6, 1, 59, 12)):
            outcome = replay["results"][phase]
            counts = outcome["submissions"]["correct_out_of_four"]
            self.assertEqual(counts["base"], [before, 0, 0, 0, settled - before])
            self.assertEqual(counts["plus"], [after, 0, 0, 0, settled - after])
            self.assertEqual(outcome["submissions"]["changes_to_plus"]["base"]["regressed"], [])
            changes = outcome["input_limits"]["changes_to_plus"]["base"]
            self.assertEqual(len(changes["corrected"]), fixed)
            self.assertEqual(changes["regressed"],
                             [dict(case="ballots/gcc-margin/1048576/sequential", ms=8, native=AC)])
        timeouts = {(r["program"], r["ms"]): r["timeouts"] for r in replay["rows"] if r["timeouts"]}
        self.assertEqual(timeouts["ballots/gcc-margin", 8], ["ballots/gcc-margin/1048576/scattered"])
        missed = [r["timeouts"] for r in replay["rows"]
                  if r["timeouts"] and max(r["peaks_ns"]["plus"]) <= r["ms"] * 1_000_000]
        self.assertEqual(missed, [["ballots/rust-counts/1048576/scattered"]])

    def test_repeated_errors_on_return_intervals_only(self):
        replay = self.report["repeats"]["reuse"]
        methods = self.report["transfer"]["methods"]
        self.assertEqual(methods["clear"], 12)
        for arm in study.comparison.CLIENTS:
            self.assertEqual(methods["clients"][arm]["correct"], 12)
            for phase, missed, correct in (("original", 22, 474), ("repeat", 25, 476), ("pooled", 22, 468)):
                stats = replay["results"][phase]
                self.assertEqual(stats["input_limits"]["correct_out_of_four"][arm], [missed, 0, 0, 0, correct])
                submissions = stats["submissions"]
                self.assertEqual(submissions["correct_out_of_four"][arm], [5, 0, 0, 0, 59])
                self.assertEqual(submissions["first"][arm],
                                 [dict(n=64, correct=59, missed_timeouts=5, false_timeouts=0)] * 2)
            missed_limits = {(r["program"], r["ms"]) for r in replay["rows"]
                             if r["timeouts"] and max(r["peaks_ns"][arm]) <= r["ms"] * 1_000_000}
            self.assertEqual(missed_limits, {("recency/gcc-columns", 16), ("recency/gcc-records", 16),
                                             ("recency/rust-columns", 8), ("recency/rust-columns", 16),
                                             ("recency/rust-records", 16)})

    def test_submission_timeouts_include_the_same_number_of_misses_as_the_input_check(self):
        report = self.report
        evidence = report["timeout_inputs"]
        checks = [(evidence["overall"], report["overall"]["submissions"])]
        for group in ("compute", "reuse"):
            for phase, stats in report["repeats"][group]["results"].items():
                checks.append((evidence[group][phase], stats["submissions"]))
        for inputs, decisions in checks:
            for arm, records in inputs["clients"].items():
                runs = records["runs"]
                self.assertEqual(len(runs), 2 if arm == "native" else 4)
                for counts in runs:
                    self.assertEqual(sum(counts.values()), inputs["submission_timeouts"])
                first = runs if arm == "native" else runs[::2]
                self.assertEqual([r["missed"] for r in first],
                                 [r["missed_timeouts"] for r in decisions["first"][arm]])

    def test_native_repeats_do_not_add_original_inputs_or_change_predictions(self):
        report = self.report
        self.assertEqual(report["repeats"].keys(), {"compute", "reuse"})
        for key, replay in report["repeats"].items():
            self.assertEqual(replay["requests"], study.worker.TRANSFERS[key].registration)
            self.assertEqual((replay["native_launches"], replay["control_change"]["inputs"]), (6144, 64))
            self.assertEqual(len({(r["program"], r["ms"]) for r in replay["rows"]}), 64)
            for r in replay["rows"]:
                self.assertEqual(r["pooled"] == TLE, bool(r["timeouts"]))
                self.assertTrue(all(n.startswith(r["program"] + "/") for n in r["timeouts"]))
            for unit, count in (("input_limits", 512), ("submissions", 64)):
                self.assertEqual(replay["results"]["original"][unit], report["original"][key][unit])
                for part in ("original", "repeat", "pooled"):
                    summary = replay["results"][part][unit]
                    for arm in study.comparison.CLIENTS:
                        self.assertEqual(sum(summary["correct_out_of_four"][arm]) + summary["excluded"], count)
        self.assertEqual(report["selected"]["native_launches"], 53136)
        self.assertEqual(report["selected"]["pooled"]["matched"]["confirmed"], 69)
        self.assertEqual((report["recheck"]["cases"], report["recheck"]["native_launches"]), (184, 2592))
