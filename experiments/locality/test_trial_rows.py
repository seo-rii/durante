"""Keep both row samplers on the same registered programs, schedules and native votes."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, revision, trial_dispatch, trial_limits, trial_rows as study
from . import trial_v15r1, worker_clock
from .device_votes import AC, TLE
from collect import Invalid


class CopiedRows(TestCase):
    def test_both_clients_run_every_registered_input_in_the_original_order(self):
        self.assertEqual(study.CLIENTS, dict(
            base="6539d71f957f70c923c213dda7d0c1fcbb6750ae28373ae4686f84a764dfd2a2",
            plus="0512ab431663278cf046f3e5821fc6a96b5c39acd66b5b4440b31ef240163749"))
        batches = dict(trial_dispatch.BATCHES, unseen=trial_limits.UNSEEN)
        original = {name: panel for batch in batches.values() for name, panel in batch.studies.items()}
        panels = dict(study.studies())
        self.assertEqual(study.BATCHES.keys(), batches.keys())
        self.assertEqual(panels.keys(), original.keys())
        self.assertEqual((len(batches), len(panels)), (26, 61))
        launches = 0
        for name, panel in panels.items():
            with self.subTest(problem=name):
                self.assertEqual(panel.registration, original[name].registration)
                self.assertEqual(panel.clients, study.CLIENTS)
                self.assertTrue(panel.isolated_timer)
                self.assertEqual(panel.timer_seconds, 60)
                counts = {(case, arm): n for case in panel.labels()
                          for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
                for cpu in (0, 2):
                    rows = list(panel.schedule(cpu))
                    self.assertEqual(rows, list(original[name].schedule(cpu)))
                    self.assertEqual(Counter(rows), counts)
                    launches += len(rows)
        self.assertEqual(launches, 45_408)

    def test_archive_and_panel_reject_mixed_identities(self):
        for cpu in (False, 1, 2.0):
            with self.subTest(cpu=cpu), self.assertRaises(Invalid):
                study.read(cpu)
        data = study.read(0)
        panel = dict(study.studies())["prefixes"]
        run = data["prefixes"]
        plan, frozen = panel.plan(), model.read_model()
        readings = panel.checked(run, 0, plan, frozen)
        wide = readings["rust-trie/262144/wide"]
        self.assertGreater(min(r["load_delay_x4"] for r in wide["plus"]),
                           max(r["load_delay_x4"] for r in wide["base"]))
        with self.assertRaises(Invalid):
            panel.checked(run, 2, plan, frozen)
        swapped = dict(base=study.CLIENTS["plus"], plus=study.CLIENTS["base"])
        changed = dict(run, meta=dict(run["meta"], clients=swapped))
        with self.assertRaises(Invalid):
            panel.checked(changed, 0, plan, frozen)
        altered = dict(data, prefixes=changed)
        with patch.object(revision, "read", return_value=altered), self.assertRaises(Invalid):
            study.read(0)
        # A matching fingerprint is insufficient if a panel is absent.
        incomplete = dict(prefixes=run)
        with patch.object(revision, "read", return_value=incomplete):
            with patch.dict(study.PINS, {0: model.fingerprint(incomplete)}), self.assertRaises(Invalid):
                study.read(0)

    def test_paired_replays_keep_the_same_native_targets_and_outlier_identity(self):
        report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["launches"], 45_408)
        delay = report["delays"]
        self.assertEqual((delay["cases"], delay["higher"]["count"], delay["lower"]["count"], delay["overlap"]),
                         (1_892, 7, 0, 1_885))
        self.assertEqual(delay["higher"]["largest"][0]["case"], "prefixes/rust-trie/262144/wide")
        self.assertEqual(report["cost"]["base"]["both_ns"], 850_515_313_000)
        self.assertEqual(report["cost"]["plus"]["both_ns"], 854_752_263_000)
        for cpu in (0, 2):
            self.assertEqual(report["cost_by_cpu"][cpu]["n"], 1_892)
        history = report["history"]
        for pair, cases, settled in ((history["cross_validation"], 1660, 12894),
                                     (history["frozen"], 1660, 12894),
                                     (report["density"], 48, 372), (report["unseen"], 72, 562)):
            self.assertEqual(pair["base"]["absolute"]["worker"], pair["plus"]["absolute"]["worker"])
            for arm in study.CLIENTS:
                self.assertEqual(pair[arm]["cases"], cases)
                for cpu in (0, 2):
                    self.assertEqual(pair[arm]["decisions"][f"projected_cpu{cpu}"]["n"], settled)
            matrix = pair["repeat_decisions"]["correct_counts"]
            self.assertEqual(sum(map(sum, matrix)), settled)
            for old, tracked in zip(pair["base"]["largest_errors"], pair["prior_outliers"], strict=True):
                for key in ("problem", "label", "cpu", "target_x2"):
                    self.assertEqual(tracked[key], old[key])
                self.assertEqual(tracked["base_ns"], old["projected"])
        wide = next(r for r in history["frozen"]["prior_outliers"]
                    if (r["problem"], r["label"]) == ("prefixes", "rust-trie/262144/wide"))
        self.assertEqual((wide["cpu"], wide["target_x2"]), (0, 372_168_000))
        self.assertEqual((wide["base_ns"], wide["plus_ns"]), (20_675_002, 31_092_248))

    def test_delay_ranges_use_all_repeats_and_count_touching_ranges_as_overlap(self):
        # The same build and input label can appear in unrelated problems.
        observations = {
            ("first", "x"): ([1, 3, 2, 5], [9, 10, 8, 11]),
            ("second", "x"): ([12, 11, 8, 10], [1, 2, 4, 2]),
            ("first", "touch"): ([1, 2, 4, 5], [7, 8, 6, 5]),
            ("first", "overlap"): ([1, 2, 3, 7], [4, 8, 5, 9]),
        }
        runs = []
        for start in (0, 2):
            run = dict(first=dict(rows=[]), second=dict(rows=[]))
            for (problem, case), values in observations.items():
                rows = run[problem]["rows"]
                rows.append(dict(case=case, arm="native"))
                for arm, samples in zip(("base", "plus"), values, strict=True):
                    rows.extend(dict(case=case, arm=arm, activity=dict(load_delay_x4=delay))
                                for delay in samples[start:start + 2])
            runs.append(run)
        report = study.delay_ranges(runs)
        self.assertEqual((report["cases"], report["overlap"]), (4, 2))
        for key, name, gap in (("higher", "first/x", 3), ("lower", "second/x", 4)):
            self.assertEqual(report[key]["count"], 1)
            largest, = report[key]["largest"]
            self.assertEqual((largest["case"], largest["gap"]), (name, gap))
        runs[1]["second"]["rows"].pop()
        with self.assertRaises(Invalid):
            study.delay_ranges(runs)

    def test_cost_ratios_use_both_repeats_without_weighting_large_programs_more(self):
        def run(reverse):
            rows = [dict(case="cold", arm="native", cpu_ns=10**9)]
            for case, a, b in (("cold", (900, 100), (600, 1400)),
                               ("warm", (10, 10), (17, 3)), ("short", (1, 3), (1, 1))):
                for arm, pair in zip(("base", "plus"), (b, a) if reverse else (a, b), strict=True):
                    rows.extend(dict(case=case, arm=arm, cpu_ns=v) for v in pair)
            return dict(panel=dict(rows=rows))

        a, b = run(False), run(True)
        result = study.relative_cost([a, b])
        self.assertEqual(result[0], dict(n=3, median=1, p05=0.5, p95=2, faster=1, equal=1))
        self.assertEqual(result[2], result[0])
        b["panel"]["rows"] = b["panel"]["rows"][:-2]
        with self.assertRaises(Invalid):
            study.relative_cost([a, b])

    def test_deadline_bands_follow_each_clients_first_report_on_each_cpu(self):
        def group(a, b):
            samples = {("p", "x", cpu): [(ns, 0, 0, 0), (a + b - ns, 0, 0, 0)]
                       for cpu, ns in ((0, a), (2, b))}
            cell = dict(cpu0=[AC, TLE, TLE], cpu2=[AC, TLE, TLE])
            specs = [dict(problem="p", label="x")]
            return dict(batch=dict(specs=specs, cells={(0, 2): cell}, samples=samples))

        clocks = dict(batch=(None, worker_clock.Clock(1_000_000, 0, 0, 0, 0)))
        before, after = group(1_000_000, 2_000_001), group(2_000_001, 1_000_000)
        diff = trial_v15r1.changes(before, after, clocks, clients=("base", "plus"))
        self.assertEqual(diff["changed_problems"], dict(p=dict(corrected_cpu0=1, regressed_cpu2=1)))
        bands = diff["outside_bands"]
        self.assertEqual(set(bands), {"base", "plus"})
        for client, missed, correct in (("base", 0, 2), ("plus", 2, 0)):
            self.assertEqual(bands[client][missed]["200"]["missed_timeouts"], 1)
            self.assertEqual(bands[client][correct]["200"]["n"], 0)
        with self.assertRaises(Invalid):
            trial_v15r1.changes(before, after, clocks, clients=("base", "base"))

    def test_unanimous_corrections_exclude_split_predictions_and_split_native_votes(self):
        # Each pair has a first and a second reading from the same CPU.
        def client(times):
            specs, cells, samples = [], {}, {}
            for i, values in enumerate(times):
                specs.append(dict(problem="p", label=str(i)))
                cells[i, 2] = dict(cpu0=[TLE, AC, AC], cpu2=[AC, AC, AC])
                for cpu in (0, 2):
                    samples["p", str(i), cpu] = [(2_000_000 + v, 0, 0, 0) for v in values[cpu:cpu + 2]]
            cells[2, 2] = dict(cpu0=[TLE, TLE, TLE], cpu2=[AC, TLE, TLE])
            cells[4, 2]["cpu0"][-1] = TLE
            return dict(batch=dict(specs=specs, cells=cells, samples=samples))

        equal, over = [0] * 4, [1] * 4
        before = client([over, equal, [1, 1, 1, 0], equal, over])
        after = client([equal, over, over, [1, 0, 0, 1], equal])
        clocks = dict(batch=(None, worker_clock.Clock(1_000_000, 0, 0, 0, 0)))
        report = study.repeat_decisions(before, after, clocks)
        self.assertEqual((report["corrected"], report["regressed"]), (1, 1))
        self.assertEqual((report["base_split"], report["plus_split"]), (1, 1))
        matrix = report["correct_counts"]
        self.assertEqual((matrix[3][4], matrix[4][2], sum(map(sum, matrix))), (1, 1, 4))
        after["batch"]["samples"]["p", "0", 2].pop()
        with self.assertRaises(Invalid):
            study.repeat_decisions(before, after, clocks)
