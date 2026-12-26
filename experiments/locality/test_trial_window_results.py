"""Check the selected limits and repeated controls with synthetic and archived native replies."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase
from unittest.mock import call, patch

from . import trial_window_results as study
from .device_votes import AC, TLE
from collect import Invalid


MS = 1_000_000
GRID = [3, 5, 7, 16]


def unanimous(status):
    return {"cpu0": [status] * 3, "cpu2": [status] * 3}


def panel():
    """Four programs with two inputs each. Only the second input determines each old peak."""
    native, estimates, votes, specs = {}, {}, {}, []
    for build, duration, estimate in (("a", 4, 3), ("b", 5, 6), ("c", 8, 7), ("d", 6, 6)):
        for sample in ("x", "y"):
            name = f"p/{build}/{sample}"
            native[name] = [(1 if sample == "x" else duration) * MS] * 4
            estimates[name] = [(1 if sample == "x" else estimate) * MS] * 4
            votes[name, 2] = unanimous(AC if sample == "x" else TLE)
            votes[name, 16] = unanimous(AC)
            fixed = {ms: study.model.fingerprint([name, ms]) for ms in GRID}
            specs.append(dict(case=name, fixed=fixed, expected_sha256=study.model.fingerprint(sample)))
    selected = dict(grids={"p": GRID}, targets={
        "p/a": dict(ms=3, miss=True, control=16, window=[3, 3]),
        "p/b": dict(ms=5, miss=False, control=16, window=[5, 5]),
        "p/c": dict(ms=7, miss=True, control=16, window=[7, 7]),
    })
    readings = {arm: deepcopy(estimates) for arm in study.comparison.CLIENTS}
    changed = {arm: deepcopy(estimates) for arm in ("installed", "plus")}
    # Correct the missed timeout on a. The peak input changes between repeats.
    changed["installed"]["p/a/x"] = [4 * MS, MS] * 2
    changed["installed"]["p/a/y"] = [3 * MS, 5 * MS] * 2
    groups = dict(history=set(native), prospective=set(), unseen=set(), later={"other/a/x"})
    data = dict(readings=readings, native=native, changed=changed, votes=votes)
    return selected, specs, groups, data


def duration(name, ms, cpu, repeat):
    """Include opposite first votes, split votes, and a changed control verdict."""
    if ms == 16:
        if name == "p/d/y" or (name == "p/c/y" and cpu == 0 and repeat == 1):
            return 16 * MS + 1
        if name == "p/b/y":
            return 5 * MS
        return (4 if name == "p/a/y" else 1) * MS + 10 * cpu + repeat
    if name == "p/a/y" and ms == 3:
        return ms * MS + int(repeat != 0 or cpu == 2)
    if name == "p/a/x" and ms == 3:
        return ms * MS + int(repeat == 2)
    if name == "p/b/y" and ms == 5:
        return 5 * MS + 1
    if name == "p/c/y" and ms == 7:
        return 7 * MS + int(cpu == 2)
    return MS


def capture(cpu, specs):
    meta = dict(cpu=cpu, sha256=dict(server=study.replay.trial_v15r1.SERVER))
    rows, rounds = [], Counter()
    for pair in range(len(specs) // 2):
        trials = []
        for index, ms in study.replay.worker.window_schedule(pair, GRID, cpu):
            repeat = rounds[index, ms]
            rounds[index, ms] += 1
            spec = specs[index]
            ns = duration(spec["case"], ms, cpu, repeat)
            over = ns > ms * MS
            accounting = dict(wait_target_ns=ns, wait_user_ns=ns, wait_system_ns=0, selected_source="wait_rusage",
                              process_clock_peak_ns=ns - 1, rusage_baseline_ns=0, process_clock_baseline_ns=0)
            result = dict(status=TLE if over else AC, cpu_time_ns=ns, cpu_time_ms=(ns + MS - 1) // MS,
                          exit_code=0, verdict_source="cpu_time_final" if over else "stdout", cpu_accounting=accounting)
            receipt = dict(result=result, request_sha256=spec["fixed"][ms], stdout_sha256=spec["expected_sha256"],
                           sse_sha256=study.model.fingerprint([cpu, index, ms, repeat]))
            trials.append(dict(index=index, limit_ms=ms, elapsed_ns=ns + MS, receipt=receipt))
        rows.append(dict(pair=pair, trials=trials))
    return dict(meta=meta, rows=rows)


class WindowResults(TestCase):
    def setUp(self):
        self.selection, self.specs, self.groups, self.data = panel()
        self.captures = [capture(cpu, self.specs) for cpu in (0, 2)]
        self.enterContext(patch.object(study.trial_limits, "read", side_effect=lambda cpu, batch: {"meta": {"cpu": cpu}}))
        self.enterContext(patch.object(study.replay, "PLAN_SHA256", study.model.fingerprint(self.selection)))

    def test_read_requires_the_registered_cpu_and_exact_digest(self):
        pins = {0: study.model.fingerprint(self.captures[0])}
        with patch.object(study, "PINS", pins), \
             patch.object(study.trial_counters.revision, "read", return_value=self.captures[0]) as read:
            for cpu in (False, 0.0, 1, 2):
                with self.assertRaisesRegex(Invalid, "CPU"):
                    study.read(cpu)
            read.assert_not_called()
            self.assertEqual(study.read(0), self.captures[0])
            self.assertEqual(read.call_args.args[0].name, "window-limits-cpu0.json.gz")
            read.return_value = self.captures[1]
            with self.assertRaisesRegex(Invalid, "archive"):
                study.read(0)

    def test_control_order_excludes_each_first_run_and_marks_timeouts(self):
        votes, controls = study.receipts(self.specs, self.captures)
        self.assertEqual(len(votes), 32)
        self.assertEqual(votes["p/a/y", 3], dict(cpu0=[AC, TLE, TLE], cpu2=[TLE] * 3))
        self.assertEqual(controls["p/a/x"], [MS + 1, MS + 2, MS + 21, MS + 22])
        self.assertEqual(controls["p/c/y"], [None, MS + 2, MS + 21, MS + 22])
        self.assertEqual(controls["p/d/y"], [None] * 4)

    def test_missing_reordered_or_reused_receipts_fail_before_scoring(self):
        for captures in (self.captures[:1], self.captures[::-1], self.captures * 2):
            with self.assertRaises(ValueError):
                study.receipts(self.specs, captures)
        first = self.captures[0]["rows"][0]["trials"][0]["receipt"]
        for change in (lambda trials: trials.pop(), lambda trials: trials.reverse(),
                       lambda trials: trials[0]["receipt"].update(sse_sha256=first["sse_sha256"]),
                       lambda trials: trials[0]["receipt"].update(request_sha256="0" * 64)):
            changed = deepcopy(self.captures)
            change(changed[1]["rows"][0]["trials"])
            with self.assertRaises(ValueError):
                study.receipts(self.specs, changed)
        with patch.object(study.trial_limits, "collect_votes", return_value={}):
            with self.assertRaisesRegex(Invalid, "missing window receipts"):
                study.receipts(self.specs, self.captures)

    def test_selection_ignores_later_cohorts_but_binds_the_installed_predictions(self):
        self.data["votes"]["other/a/x", 16] = unanimous(TLE)
        study.original(self.selection, self.groups, self.data)
        different = deepcopy(self.selection)
        different["targets"]["p/a"]["ms"] = 4
        with self.assertRaisesRegex(Invalid, "selection"):
            study.original(different, self.groups, self.data)
        self.data["readings"]["installed"]["p/a/y"][1] += 1
        with self.assertRaisesRegex(Invalid, "selection"):
            study.original(self.selection, self.groups, self.data)

    def test_control_projection_and_drift_keep_censored_times_out_of_ratios(self):
        exact, late = [3 * MS] * 4, [3 * MS + 1] * 4
        partial = [3 * MS, None, 3 * MS + 1, 3 * MS]
        self.assertEqual(study.classify([exact], 3), AC)
        self.assertEqual(study.classify([partial, late], 3), TLE)
        self.assertIsNone(study.classify([partial, exact], 3))
        self.assertIsNone(study.classify([exact[:2] + late[2:]], 3))
        for bad in ([], [[]], [exact[:-1]], [[False] * 4], [[-1] * 4]):
            with self.assertRaisesRegex(Invalid, "control times"):
                study.classify(bad, 3)
        old = {k: [2] * 4 for k in "abc"}
        new = dict(a=[1] * 4, b=[1, 5, 5, 5], c=partial)
        report = study.drift(old.keys(), old, new)
        self.assertEqual((report["inputs"], report["censored"], report["median_ratio"]), (3, 1, 1.25))
        self.assertEqual((report["factors"]["n"], report["factors"]["median"]), (2, 2))
        self.assertEqual(study.drift({"c"}, old, new), dict(inputs=1, censored=1, median_ratio=None, factors=None))
        reverse = study.drift(old.keys(), new, old)
        self.assertEqual((reverse["inputs"], reverse["censored"], reverse["median_ratio"]), (3, 1, 1.25))
        both = study.drift(old.keys(), dict(old, a=partial), new)
        self.assertEqual((both["inputs"], both["censored"], both["median_ratio"]), (3, 2, 2.0))
        for wrong in ([1] * 3, [True] * 4, [1, 1, 1, 0]):
            with self.assertRaisesRegex(Invalid, "control times"):
                study.drift({"a"}, old, dict(a=wrong))
            with self.assertRaisesRegex(Invalid, "control times"):
                study.drift({"a"}, dict(a=wrong), new)

    def test_endpoint_includes_mixed_and_enforces_each_repeat_at_the_chosen_limit(self):
        for miss, expected in ((True, TLE), (False, AC)):
            target = dict(ms=3, miss=miss, control=16, window=[3, 4])
            times = [3 * MS + int(not miss)] * 4
            opposite = AC if miss else TLE
            results = [study.endpoint(3, target, times, status) for status in (expected, opposite, None)]
            self.assertEqual(results, ["confirmed", "refuted", "mixed"])
            self.assertEqual(study.counts(dict(result=r) for r in results), dict(confirmed=1, refuted=1, mixed=1))
            for bad in (dict(target, ms=4), dict(target, control=3), dict(target, window=[4, 5])):
                with self.assertRaisesRegex(Invalid, "window"):
                    study.endpoint(3, bad, times, expected)
            for bad in (times[:-1], times[:-1] + [3 * MS + int(miss)], [-1] * 4, [True] * 4):
                with self.assertRaisesRegex(Invalid, "window"):
                    study.endpoint(3, target, bad, expected)

    def test_examine_requires_the_registered_grid_targets_and_original_pass(self):
        evidence = study.receipts(self.specs, self.captures)
        for change in (lambda s: s["grids"]["p"].reverse(),
                       lambda s: s["targets"]["p/a"].update(control=17),
                       lambda s: s["targets"].update({"p/unknown": s["targets"]["p/a"]})):
            selected = deepcopy(self.selection)
            change(selected)
            with self.assertRaises(Invalid):
                study.examine(selected, self.specs, self.data, *evidence)
        self.data["votes"]["p/a/y", 16] = unanimous(TLE)
        with self.assertRaisesRegex(Invalid, "original maximum"):
            study.examine(self.selection, self.specs, self.data, *evidence)

    def test_score_separates_targets_other_builds_and_changed_controls(self):
        with patch.object(study.replay, "registered", return_value=(self.selection, self.specs)), \
             patch.object(study, "read", side_effect=self.captures) as read, \
             patch.object(study.change, "collect", return_value=(self.groups, self.data)):
            result = study.score()
        self.assertEqual(read.call_args_list, [call(0), call(2)])
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual((result["inputs"], result["native_launches"], result["submitted"]), (8, 192, 16))
        self.assertEqual(result["matched"], dict(confirmed=1, refuted=1, mixed=1))
        self.assertEqual(result["by_direction"], dict(missed_timeouts=dict(confirmed=1, refuted=0, mixed=1),
                                                      false_timeouts=dict(confirmed=0, refuted=1, mixed=0)))
        self.assertEqual({k: v["control_projection"] for k, v in result["targets"].items()},
                         {"p/a": TLE, "p/b": AC, "p/c": None})
        rows = result["decisions"]
        self.assertEqual(Counter(r["role"] for r in rows), dict(targeted=3, others=9, controls=4))
        self.assertEqual([(r["program"], r["limit_ms"]) for r in rows],
                         [(f"p/{build}", ms) for build in "abcd" for ms in GRID])
        self.assertEqual(rows[0]["first"], [AC, TLE])
        self.assertEqual(rows[0]["native"], TLE)
        self.assertEqual(rows[0]["peaks"]["installed_adjusted"], [4 * MS, 5 * MS] * 2)
        self.assertEqual(rows[-1]["native"], TLE)
        self.assertEqual(result["drift"]["censored"], 2)
        selected = result["predictions"]["targeted"]
        self.assertEqual(selected["excluded"], 1)
        self.assertEqual(selected["correct_out_of_four"]["installed"], [1, 0, 0, 0, 1])
        self.assertEqual(selected["changes_to_installed_adjusted"]["installed"]["corrected"],
                         [dict(case="p/a", ms=3, native=TLE)])
        controls = result["predictions"]["controls"]
        self.assertEqual(controls["excluded"], 1)
        self.assertEqual(controls["correct_out_of_four"]["installed"], [1, 0, 0, 0, 2])


class WindowArchive(TestCase):
    def test_registered_directions_and_control_runs(self):
        report = study.score()
        self.assertEqual((report["problems"], report["inputs"], report["native_launches"], report["submitted"]),
                         (48, 1_408, 26_568, 612))
        self.assertEqual(report["matched"], dict(confirmed=76, refuted=20, mixed=14))
        self.assertEqual(report["by_direction"], dict(missed_timeouts=dict(confirmed=66, refuted=2, mixed=6),
                                                      false_timeouts=dict(confirmed=10, refuted=18, mixed=8)))
        self.assertEqual(Counter(r["role"] for r in report["decisions"]), dict(targeted=110, others=310, controls=192))
        self.assertEqual(report["drift"]["censored"], 0)
        self.assertAlmostEqual(report["drift"]["median_ratio"], 1.068542444132768)
        self.assertEqual(sum(t["control_projection"] == t["native"] and t["native"] is not None
                             for t in report["targets"].values()), 91)
        for role, mixed, bad, good in (("targeted", 14, 76, 20), ("others", 18, 53, 239), ("controls", 0, 0, 192)):
            result = report["predictions"][role]
            self.assertEqual(result["excluded"], mixed)
            self.assertEqual(result["correct_out_of_four"]["installed"], [bad, 0, 0, 0, good])
        self.assertEqual(report["predictions"]["others"]["correct_out_of_four"]["installed_adjusted"],
                         [52, 0, 0, 1, 239])
        self.assertEqual([r["native"] for r in report["decisions"] if r["role"] == "controls"], [AC] * 192)

    def test_unregistered_cpu(self):
        for cpu in (True, 0.0, 1, 3):
            with self.subTest(cpu=cpu), self.assertRaisesRegex(Invalid, "CPU"):
                study.read(cpu)
