"""Guard both orders, the declared selection subset and the two timing components."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, trial_entry as entry
from collect import Invalid


class Entry(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = entry.cases()
        cls.frozen = model.read_model()

    def test_balanced_schedule_by_executable_and_input(self):
        self.assertEqual(len(self.specs), 1964)
        self.assertEqual(len({r["binary"] for r in self.specs}), 256)
        self.assertEqual(len({r["stdin"] for r in self.specs}), 491)
        problems = [r["name"].split("/", 1)[0] for r in self.specs]
        self.assertEqual((len(set(problems)), len(set(problems) - entry.SCREEN)), (64, 55))
        self.assertEqual(sum(p in entry.SCREEN for p in problems), 220)
        forward, reverse = [list(entry.schedule(self.specs, cpu)) for cpu in entry.CPUS]
        for i, ((spec, order), (other, swapped)) in enumerate(zip(forward, reversed(reverse), strict=True)):
            self.assertEqual(spec, other)
            a, b = ("plus", "base") if i % 2 else ("base", "plus")
            self.assertEqual(order, (a, b, b, a))
            self.assertEqual(swapped, (b, a, a, b))

    def test_capture_identifies_runtime_clients_and_each_answer(self):
        for cpu in (False, 1, 2, 3.0):
            with self.assertRaises(Invalid):
                entry.read(cpu)
        with patch.dict(entry.PINS, {0: "0" * 64}), self.assertRaises(Invalid):
            entry.read(0)
        data = entry.read(0)
        for changes in (dict(cpu=False), dict(clock=1), dict(core=self.frozen["engine"]["core"]),
                        dict(clients={k: entry.CLIENTS["base"] for k in entry.CLIENTS}),
                        dict(registration="0" * 64), dict(wall_timeout_ms=5000)):
            with self.subTest(changes=changes), self.assertRaises(Invalid):
                entry.checked(dict(data, meta=dict(data["meta"], **changes)), 0, self.specs, self.frozen)
        rows = data["rows"]
        bad = [rows[:-1], [rows[1], rows[0], *rows[2:]]]
        for changes in (dict(case=rows[4]["case"]), dict(stdout_sha256="0" * 64), dict(peak_kib=True),
                        dict(user_us=True), dict(system_us=rows[0]["system_us"] + 1),
                        dict(cpu_ns=rows[0]["cpu_ns"] + 1000), dict(worker_ns=1)):
            bad.append([dict(rows[0], **changes), *rows[1:]])
        for changed in bad:
            with self.assertRaises(Invalid):
                entry.checked(dict(data, rows=changed), 0, self.specs, self.frozen)

    def test_native_brackets_and_case_identity(self):
        data = entry.read(0)
        spec, _ = next(entry.schedule(self.specs, 0))
        sample = data["rows"][:4]
        specs = [spec]
        panel = entry.Panel(entry.CLIENTS, model.fingerprint(specs), cpus=(1, 2), native_each_side=2)
        meta = dict(data["meta"], **entry.protocol(1, self.frozen, panel))
        native = dict({k: v for k, v in sample[0].items() if k not in entry.trial_counters.FIELDS}, arm="native")
        rows = [native, native, *sample, native, native]
        self.assertEqual([r["arm"] for r in rows], list(next(entry.schedule(specs, 1, panel))[1]))
        self.assertEqual(next(entry.schedule(specs, 2, panel))[1][2:6], ("plus", "base", "base", "plus"))
        run = dict(meta=meta, rows=rows)
        group = entry.checked(run, 1, specs, self.frozen, panel)[spec["name"]]
        self.assertEqual(group["native"], [native["cpu_ns"]] * 4)
        self.assertEqual([len(group[k]) for k in panel.clients], [2, 2])
        for cpu, sequence in ((1, sample), (2, [sample[i] for i in (1, 0, 3, 2)])):
            capture = dict(meta=dict(meta, cpu=cpu), rows=[native, native, *sequence, native, native])
            groups, ordered = entry.checked_run(capture, cpu, specs, self.frozen, panel)
            self.assertEqual(len(ordered), len(sequence))
            for raw, priced in zip(sequence, ordered, strict=True):
                self.assertEqual(priced.keys() - raw.keys(), {"estimate_ns", "worker_ns"})
                self.assertEqual({k: priced[k] for k in raw}, raw)
                self.assertIn(priced, groups[spec["name"]][raw["arm"]])
            for key in ("estimate_ns", "worker_ns"):
                injected = [*capture["rows"]]
                injected[2] = dict(injected[2], **{key: ordered[0][key]})
                with self.assertRaises(Invalid):
                    entry.checked_run(dict(capture, rows=injected), cpu, specs, self.frozen, panel)
        for bad in (dict(native, instructions=1), dict(native, wall_ns=False), dict(native, arm="base")):
            with self.assertRaises(Invalid):
                entry.checked(dict(run, rows=[bad, *rows[1:]]), 1, specs, self.frozen, panel)
        with self.assertRaises(Invalid):
            entry.checked(run, 1, [dict(specs[0], binary="other")], self.frozen, panel)
        with self.assertRaises(Invalid):
            entry.checked(run, 1, specs, self.frozen)

    def test_worker_times_require_the_same_registered_votes(self):
        spec = dict(name="problem/case", binary="binary", stdin="input", stdout="answer")
        request = dict(problem="problem", label="case", binary_sha256="binary",
                       input_sha256="input", expected_sha256="answer")
        a, b = entry.votes.AC, entry.votes.TLE
        group = dict(finishes={("problem", "case"): [[99, 50, 60], [300, 70, 80]]},
                     panels={"problem": {}}, specs=[request],
                     cells={(0, 8): {"cpu0": [a, a, b], "cpu2": [a, b, b]},
                            (0, 16): {"cpu0": [b, a, a], "cpu2": [b, a, a]}})
        with patch.object(entry, "native_groups", return_value=[group]):
            limits, times = entry.references([spec])
            self.assertEqual(limits, {("problem/case", 8): None, ("problem/case", 16): a})
            self.assertEqual(times, {"problem/case": 260})
            for bad in ([], [spec, spec], [dict(spec, stdin="other")], [dict(spec, stdout="other")]):
                with self.assertRaises(Invalid):
                    entry.references(bad)
            with self.assertRaisesRegex(Invalid, "repeated problem"):
                entry.references([spec], groups=[group, group])
            with self.assertRaisesRegex(Invalid, "different native timings"):
                entry.references([spec], groups=[dict(group, finishes={("problem", "case"): [[1], [2]]})])
            group["cells"].clear()
            with self.assertRaises(Invalid):
                entry.references([spec])

    def test_all_native_targets_match_the_frozen_replay(self):
        with patch.object(entry.trial_prospective, "measurements", side_effect=AssertionError):
            groups = list(entry.native_groups())
        self.assertEqual(len(groups), 2 + len(entry.phase_summary.HISTORY))
        for group in groups:
            self.assertEqual(set(group["cells"]), {(i, limit) for i in range(len(group["specs"]))
                                                  for limit in group["deadlines"]})
        for start, cases, problems in ((2, 1116, 30), (16, 688, 31)):
            grid = {start << n for n in range(8)}
            rows = [s for g in groups if set(g["deadlines"]) == grid for s in g["specs"]]
            self.assertEqual((len(rows), len({s["problem"] for s in rows})), (cases, problems))
        limits, times = entry.references(self.specs, groups=groups)
        self.assertEqual((len(times), len(limits)), (1804, 14432))
        self.assertEqual(sum(v is None for v in limits.values()), 418)
        payload = dict(limits=[[name, ms, value] for (name, ms), value in sorted(limits.items())], times=times)
        self.assertEqual(model.fingerprint(payload),
                         "51797ae37a1cf50c1a21d20a46172cff204299c06f06ba3fc528d36247949295")

    def test_ratios_charge_both_runs_and_weight_quantiles_by_case(self):
        def group(a, b):
            return {arm: [dict(cpu_ns=(v + 1) * 1000, user_us=v, system_us=1) for v in values]
                    for arm, values in (("base", a), ("plus", b))}

        rows = {"cold": group((1, 997), (999, 999)), "warm": group((8, 0), (3, 5)),
                "small": group((3, 3), (1, 1))}
        score = entry.cost(rows)
        self.assertEqual(score["total"]["base"], dict(cpu_ns=1018000, user_us=1012, system_us=6))
        self.assertEqual(score["ratio"], 2014 / 1018)
        self.assertEqual((score["p05"], score["median"], score["p95"]), (0.5, 1, 2))
        self.assertEqual((score["faster"], score["equal"]), (1, 1))

    def test_deadline_equality_and_within_client_noise(self):
        def observation(ns, instructions):
            return dict.fromkeys(entry.trial_counters.FIELDS, 0) | dict(worker_ns=ns, instructions=instructions)

        a, b = observation(1_000_000, 10), observation(1_000_001, 11)
        c, d = observation(2_048_000_001, 11), observation(4_096_000_001, 11)
        score = entry.differences([(a, b), (a, c), (c, d), (d, deepcopy(d))])
        self.assertEqual(score["different_decisions"], 1 + 12)
        self.assertEqual((score["exact"], score["same_estimate"]), (2, 1))
        self.assertEqual(score["changed"], {"instructions": 2})
        for row in (a, b):
            row.update(cpu_ns=1000, user_us=0, system_us=1)
        identical = {"base": [a, b], "plus": [a, b]}
        report = entry.summarize({"districts/x": identical, "other/y": identical})
        self.assertEqual(report["between"]["different_decisions"], 0)
        self.assertEqual(report["within"]["different_decisions"], 4)

    def test_first_report_at_the_limit_and_mixed_native_votes(self):
        def readings(x, y):
            return [dict(worker_ns=v) for v in (x, y)]

        groups = {"a": dict(base=readings(1_000_000, 1_000_001), plus=readings(1_000_001, 1_000_000)),
                  "b": dict(base=readings(1, 2), plus=readings(3, 4))}
        limits = {("a", 1): entry.votes.AC, ("a", 2): None, ("b", 1): entry.votes.TLE}
        result = entry.decisions(groups, limits)
        self.assertEqual((result["excluded"], result["between"]), (1, 1))
        self.assertEqual(result["repeat_changes"], {"base": 1, "plus": 1})
        self.assertEqual(result["base"], dict(n=2, correct=1, missed_timeouts=1, false_timeouts=0))
        self.assertEqual(result["plus"], dict(n=2, correct=0, missed_timeouts=1, false_timeouts=1))

    def test_replay_uses_all_reports_without_excluding_slow_samples(self):
        result = entry.score()
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(result["launches"], 15712)
        self.assertEqual(set(result["cpus"]), {0, 3})
        for report in result["cpus"].values():
            self.assertEqual((report["screen"]["cases"], report["remaining"]["cases"]), (220, 1744))
            self.assertEqual(len(report["problems"]), 64)
            for field in ("between", "within"):
                self.assertEqual(report[field]["pairs"], 3928)
            self.assertEqual(report["decisions"]["excluded"], 418)
            for arm in entry.CLIENTS:
                self.assertEqual(report["decisions"][arm]["n"], 14_014)
                whole = report["all"]["total"][arm]
                self.assertEqual(whole["cpu_ns"], 1000 * (whole["user_us"] + whole["system_us"]))
                self.assertEqual(whole, report["screen"]["total"][arm] + report["remaining"]["total"][arm])
