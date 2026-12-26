"""The held-out schedules and earlier recordings use the same comparison and both grids."""
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, revision, trial_client_comparison as comparison,
               trial_price_recordings as price, trial_price_windows, trial_ready_results as ready,
               trial_terminal_results as study)
from collect import Invalid


class AccessChecks(TestCase):
    def test_reject_replaced_window_recordings_and_wrong_cpus(self):
        first = price.read("original", 0)
        with patch.object(revision, "read", return_value=first):
            for phase, cpu in (("repeat", 0), ("original", 2), ("original", 0.0), ("original", False),
                               ("unregistered", 0)):
                with self.subTest(phase=phase, cpu=cpu), self.assertRaises(Invalid):
                    price.read(phase, cpu)
        with self.assertRaisesRegex(Invalid, "coverage"):
            ready.collect(study.clients, study.clients.REGISTRATIONS, ready.WINDOWS)
        with self.assertRaisesRegex(Invalid, "schedules"):
            study.recordings(ready.clients)

    def test_unique_intermediate_controls_are_never_an_extra_verdict(self):
        _, specs = trial_price_windows.registered()
        seen = set()
        for phase in ("original", "repeat"):
            reference, sources = ready.windows.capture(phase, specs, seen, reader=price.read)
            self.assertEqual(sources, {"wait_rusage": 1920})
            votes, native = reference
            self.assertEqual((len(votes), len(native)), (320, 64))
            limited, times = ready.windows.select(reference, native.keys(), ready.windows.LIMITS)
            self.assertEqual(len(limited), 256)
            self.assertEqual(times, native)
            self.assertTrue(all(ms != 256 for _, ms in limited))
            with self.assertRaises(Invalid):
                ready.windows.capture(phase, specs, seen.copy(), reader=price.read)
        self.assertEqual(len(seen), 3840)

    def test_both_rounds_and_aligned_launches_survive_selection(self):
        a, b = "old/build/a", "new/build/b"
        metered = {k: {a: [3] * 4, b: [7, 5, 6, 8]} for k in ("installed", "base", "plus")}
        cpu = {k: {a: 23, b: 29} for k in metered}
        native = {a: [4] * 4, b: [5] * 4}
        panels = {}
        for grid, limits in (("original", ready.LIMITS), ("windows", ready.windows.LIMITS)):
            first = {(n, ms): "first" for n in native for ms in limits}
            again = {k: "again" for k in first}
            panels[grid] = dict(votes=first, native=native, readings=metered, times=cpu), (again, native)
        for data, (repeated, controls) in study.select(panels, {b}).values():
            self.assertEqual(data["native"], {b: [5] * 4})
            self.assertEqual(controls, data["native"])
            self.assertEqual(data["votes"].keys(), repeated.keys())
            self.assertEqual({n for n, _ in repeated}, {b})
            self.assertEqual(set(data["votes"].values()), {"first"})
            self.assertEqual(set(repeated.values()), {"again"})
            for arm in cpu:
                self.assertEqual(data["readings"][arm], {b: [7, 5, 6, 8]})
                self.assertEqual(data["times"][arm], {b: 29})
        del panels["windows"][1][0][b, 12]
        with self.assertRaisesRegex(Invalid, "incomplete"):
            study.select(panels, {b})

    def test_shift_requires_disjoint_ranges_and_all_four_estimates(self):
        left = {key: [2, 2, 3, 4] for key in "abcde"}
        right = dict(left, a=[5] * 4, b=[1] * 4, c=[4, 6, 7, 5], d=[2, 2, 4, 3])
        changes = study.differences(left, right)
        self.assertEqual([(r["case"], r["direction"]) for r in changes],
                         [("a", "higher"), ("b", "lower"), ("c", "overlap"), ("d", "overlap")])
        for wrong in ({"a": right["a"]}, dict(right, c=[1] * 3), dict(right, d=[True] * 4),
                      dict(right, a=[0] * 4)):
            with self.assertRaises(Invalid):
                study.differences(left, wrong)


class RecordedAccess(TestCase):
    def test_changes_hold_on_the_specific_input_and_the_same_two_grids(self):
        report = study.score()
        self.assertEqual(report["unique_streams"], 61_440)
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["direct_cpus"], (4, 6))
        self.assertEqual(report["worker_cpus"], (0, 2))
        self.assertEqual(report["clients"], dict(installed=model.R1_CLIENT, **study.clients.CLIENTS))
        self.assertEqual(report["sources"]["windows"],
                         {phase: {"wait_rusage": 11_520} for phase in ("original", "repeat")})
        programs = {name + "/gcc-direct" for name in ("bucketpairs", "pricebook", "twostep")}
        for part, cases, errors in (("previous", 320, (102, 70, 62)), ("new", 64, (21, 21, 17)),
                                    ("overall", 384, (123, 91, 79))):
            block = report[part]
            self.assertEqual(block["cases"], cases)
            self.assertEqual(block["direct_cost"]["overall"]["native_runs"], 16 * cases)
            self.assertEqual(block["direct_cost"]["overall"]["runs_per_client"], 4 * cases)
            self.assertEqual(block["direct_stability"]["cases"], cases)
            self.assertEqual(tuple(block["combined_limits"][k]["current_errors"] for k in comparison.CLIENTS),
                             errors)
        overall = report["overall"]
        bound = overall["combined_limits"]["plus"]
        self.assertEqual((bound["settled"], bound["excluded"], bound["rate_errors"], bound["monotone_errors"]),
                         (535, 41, 19, 8))
        for key, deadlines, settled, inputs in (("original", (32,), 348, 6), ("windows", (20, 24, 28), 187, 13)):
            grid = overall["grids"][key]
            changes = grid["changes"]["base"]
            self.assertEqual(changes["submissions"]["regressed"], [])
            self.assertEqual(changes["input_limits"]["regressed"], [])
            self.assertEqual(len(changes["input_limits"]["corrected"]), inputs)
            self.assertEqual(grid["changes"]["installed"]["submissions"]["regressed"], [])
            self.assertEqual({(r["case"], r["ms"]) for r in changes["submissions"]["corrected"]},
                             {(program, ms) for program in programs for ms in deadlines})
            causes = {(r["case"], r["ms"]): r["matching_inputs"] for r in changes["corrected_timeouts"]}
            self.assertEqual(len(causes), 3 * len(deadlines))
            for program in programs:
                for ms in deadlines:
                    source = "local" if program == "twostep/gcc-direct" and ms == 28 else "global"
                    self.assertIn(f"{program}/2097152/{source}", causes[program, ms])
            if key == "windows":
                self.assertEqual(causes["twostep/gcc-direct", 28], ["twostep/gcc-direct/2097152/local"])
            for values in grid["results"]["pooled"]["submissions"]["correct_out_of_four"].values():
                self.assertEqual(sum(values), settled)
                self.assertEqual(sum(values[1:4]), 0)
        larger = ["/".join(row["case"].split("/", 2)[:2]) for row in overall["differences"] if row["direction"] == "higher"]
        for name in programs:
            self.assertEqual(larger.count(name), 8)
        self.assertEqual(len(larger), 28)
        self.assertEqual(len(overall["differences"]), 273)
        self.assertEqual(overall["timings"]["plus"]["within"]["130"], 249)
