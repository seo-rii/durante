"""Only indistinguishable work counters can establish this bound on a direct client."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import TestCase
from unittest.mock import call, patch

from . import trial_counter_limits as study, trial_report_limits
from .device_votes import AC, TLE
from collect import Invalid


class DirectCounters(TestCase):
    def test_cli_selects_the_historical_source_and_refuses_mixed_comparisons(self):
        with patch.object(study, "score", return_value={}) as score, redirect_stdout(StringIO()):
            study.main([])
            study.main(["--tested"])
            study.main(["--stride"])
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                study.main(["--tested", "--stride"])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(score.call_args_list, [call(study.trial_uniform_pairs), call(study.trial_tested_pairs),
                                                    call(study.trial_stride_history)])
        with self.assertRaisesRegex(Invalid, "unknown direct"):
            study.score(study.trial_stride_pairs)

    def test_stride_replays_both_grids_on_the_matching_direct_clients(self):
        history, recent = study.trial_stride_history, study.trial_stride_pairs
        cpus = (4, 6)
        meta = dict(clients=dict(installed=study.model.R1_CLIENT, **recent.CLIENTS), direct_cpus=cpus)
        panels = {key: (dict(readings="current", votes=key, native="controls"), "repeat")
                  for key in ("original", "windows")}
        pooled = dict(inputs=448, limits=5376, excluded=354)
        with patch.object(study.trial_stride_results, "recordings", return_value=(meta, panels)) as load, \
             patch.object(study, "direct", return_value=(cpus, "fields")) as direct, \
             patch.object(study, "rounds", return_value=dict(pooled=pooled)) as rounds:
            result = study.recent_limits(history, cpus)
            self.assertEqual(result["pooled"], pooled)
            load.assert_called_once_with()
            direct.assert_called_once_with(recent, tuple(recent.PANELS), "current")
            rounds.assert_called_once_with(cpus, "fields", (("original", "controls"), "repeat"),
                                           (("windows", "controls"), "repeat"))
            with patch.dict(meta["clients"], plus=recent.CLIENTS["base"]), self.assertRaisesRegex(Invalid, "clients"):
                study.recent_limits(history, cpus)
            with patch.dict(panels, clear=True), self.assertRaisesRegex(Invalid, "grids"):
                study.recent_limits(history, cpus)
            with self.assertRaisesRegex(Invalid, "CPUs"):
                study.recent_limits(history, (1, 3))
            for key in ("inputs", "limits", "excluded"):
                with patch.dict(pooled, {key: pooled[key] - 1}), self.assertRaisesRegex(Invalid, "coverage"):
                    study.recent_limits(history, cpus)

    def test_key_uses_recorded_counters_and_ignores_observed_times_and_names(self):
        row = dict.fromkeys(study.trial_counters.FIELDS, 0)
        row["activity"] = dict(divides=4, changes=3)
        baseline = study.counters(row)
        other = dict(row, case="unrelated", cpu_ns=200, worker_ns=7, activity=dict(changes=3, divides=4))
        self.assertEqual(study.counters(other), baseline)
        for field in row:
            self.assertNotEqual(study.counters(dict(row, **{field: 1})), baseline)

    def test_three_identical_cases_force_one_error_until_native_votes_change(self):
        names = a, b, c = tuple("fractions/clang/" + k for k in ("a", "b", "c"))
        values = {n: ['{"instructions":10}'] * 4 for n in names}
        arms = dict(base=values, plus=values)

        def recording(ms, *answers):
            votes = {(n, ms): {cpu: [AC, v, v] for cpu in ("cpu0", "cpu2")}
                     for n, v in zip(names, answers, strict=True)}
            return votes, {n: [100] * 4 for n in names}

        initial = recording(4, TLE, TLE, AC)
        later = recording(4, AC, AC, AC)
        check = recording(256, AC, AC, AC)
        result = study.rounds((4, 6), arms, (initial, later), (check, check))
        earlier = result["original"]["clients"]["plus"]
        self.assertEqual(earlier["first"].keys(), {"cpu4", "cpu6"})
        self.assertEqual(earlier["all_runs"]["deadline_errors"], 4)
        self.assertEqual(earlier["constant_inputs"]["deadline_errors"], 1)
        row, = earlier["constant_inputs"]["conflicts"]
        self.assertEqual(row["passed"], {c: 1})
        self.assertEqual(row["timed_out"], {a: 1, b: 1})
        self.assertEqual(result["pooled"]["excluded"], 2)
        self.assertEqual(result["pooled"]["clients"]["plus"]["all_runs"]["time_errors"], 0)
        with self.assertRaisesRegex(Invalid, "duplicate counter"):
            study.rounds((4, 6), arms, (initial, later), (initial, later))
        with self.assertRaisesRegex(Invalid, "missing direct"):
            study.compare((4, 6), {"plus": {c: values[c]}}, initial[0])

    def test_one_input_can_pass_a_shorter_limit_but_fail_a_longer_one(self):
        name = "one/build/input"
        votes = {(name, ms): {"cpu0": [AC, a, a], "cpu2": [TLE, b, b]}
                 for ms, a, b in ((16, TLE, TLE), (12, AC, AC), (8, AC, TLE), (20, AC, AC))}
        fields = {"base": {name: [1, 2, 3, 4]}}
        report = study.compare((4, 6), fields, votes)
        self.assertEqual(report["excluded"], 1)
        self.assertEqual(report["native_reversals"], [dict(case=name, passed_ms=12, timed_out_ms=16)])
        bounds = report["clients"]["base"]["all_runs"]
        self.assertEqual((bounds["deadline_errors"], bounds["time_errors"]), (0, 4))

    def test_cpu_labels_must_be_distinct_integer_ids(self):
        for cpus in ((4,), (4, 4), (True, 6), (-1, 6), (4.0, 6)):
            with self.assertRaisesRegex(Invalid, "report CPUs"):
                trial_report_limits.compare({"n": [3] * 4}, {("n", 4): AC}, cpus=cpus)


class RecordedDirectCounters(TestCase):
    def test_only_the_fraction_conflict_remains_on_the_two_read_recording(self):
        report = study.score(study.trial_tested_pairs)
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["direct_cpus"], (1, 3))
        self.assertNotIn("ready", report)
        full, selected = report["history"], report["recheck"]
        self.assertEqual((full["inputs"], full["limits"], full["excluded"]), (2220, 17760, 513))
        self.assertEqual([selected[k]["excluded"] for k in ("original", "repeat", "pooled")], [7, 7, 19])
        prefix = "fractions/clang-divide/1440/"
        for arm, n in (("base", 9397), ("plus", 9538)):
            bounds = full["clients"][arm]
            self.assertEqual(bounds["all_runs"]["observations"], 68988)
            self.assertEqual(bounds["all_runs"]["deadline_errors"], 4)
            self.assertEqual(bounds["all_runs"]["time_errors"], 4)
            self.assertEqual(bounds["first"].keys(), {"cpu1", "cpu3"})
            self.assertEqual([v["time_errors"] for v in bounds["first"].values()], [1, 1])
            stable = bounds["constant_inputs"]
            self.assertEqual(stable["observations"], n)
            conflict, = stable["conflicts"]
            self.assertEqual((conflict["ms"], conflict["errors"]), (4, 1))
            self.assertEqual(conflict["passed"], {prefix + "wide/ordered": 1})
            late = {prefix + "near/ordered": 1}
            if arm == "plus":
                late[prefix + "near/shuffle"] = 1
            self.assertEqual(conflict["timed_out"], late)
            self.assertEqual(selected["original"]["clients"][arm]["constant_inputs"]["conflicts"], [conflict])
            for phase in ("repeat", "pooled"):
                self.assertEqual(selected[phase]["clients"][arm]["all_runs"]["time_errors"], 0)

    def test_common_client_separates_the_persistent_pair_but_not_inconsistent_native_votes(self):
        report = study.score()
        self.assertEqual(report["direct_cpus"], (4, 6))
        self.assertEqual(report["clients"], study.trial_uniform_pairs.CLIENTS)
        earlier = report["history"]
        self.assertEqual(earlier["native_reversals"], [])
        for arm, groups, forced in (("base", 4, 15), ("plus", 1, 4)):
            values = earlier["clients"][arm]["all_runs"]
            self.assertEqual((values["observations"], len(values["conflicts"])), (68_988, groups))
            self.assertEqual((values["time_errors"], values["deadline_errors"]), (forced, forced))
            pooled = report["recheck"]["pooled"]["clients"][arm]
            self.assertEqual(pooled["all_runs"]["observations"], 628)
            self.assertEqual(pooled["all_runs"]["time_errors"], 4 if arm == "base" else 0)
        conflict, = report["recheck"]["pooled"]["clients"]["base"]["constant_inputs"]["conflicts"]
        self.assertEqual((conflict["ms"], conflict["passed"], conflict["timed_out"]),
                         (16, {"keyslots/gcc-split/32768/dense": 1}, {"keyslots/gcc-split/32768/spread": 1}))

        reversal = dict(case="bestsum/gcc-prefix/1048576/mixed", passed_ms=12, timed_out_ms=16)
        for phase, n in (("original", 4447), ("repeat", 4430), ("pooled", 4299)):
            panel = report["ready"][phase]
            self.assertEqual(panel["native_reversals"], [reversal] if phase == "original" else [])
            for counts in panel["clients"].values():
                values = counts["all_runs"]
                self.assertEqual((values["observations"], values["deadline_errors"]), (4 * n, 0))
                self.assertEqual(values["time_errors"], 4 if phase == "original" else 0)
                self.assertEqual(counts["first"].keys(), {"cpu4", "cpu6"})
                for row in counts["first"].values():
                    self.assertEqual((row["observations"], row["time_errors"]), (n, int(phase == "original")))
