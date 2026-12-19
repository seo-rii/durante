"""Offline fitting and transfer must preserve independent cases, votes and repeats."""
from copy import deepcopy
from unittest import TestCase

from . import trial_installed as installed, trial_projection as study, trial_run
from .test_trial_rate import AC, TLE
from collect import Invalid


def example(name="p"):
    specs, timings, observed, samples = [], {}, {}, {}
    for compiler in ("gcc", "rust"):
        for method, estimate in (("a", 1_000_000), ("b", 1_000_001)):
            label = f"{compiler}-{method}/1"
            specs.append(dict(problem=name, label=label, case=f"{name}/{label}", method=method,
                              language=compiler, input_sha256=name, expected_sha256="ok",
                              binary_sha256=label, input_bytes=1))
            key = name, label
            observed[key] = [dict(cpu=c, plus=estimate, worker=33, target_x2=2 * estimate)
                             for c in study.worker.CPUS]
            timings[label] = []
            for cpu in study.worker.CPUS:
                samples[*key, cpu] = [(estimate, 10**13, 10**12, 10**11), (1, 0, 0, 0)]
                timings[label].append(dict(case=label, spec=dict(problem=name), estimates=[estimate, 1],
                                           work=estimate, references=[1]))
    panels = {name: dict(arms=dict(plus=dict(timings=timings)))}
    cells = {(i, 1): dict(cpu0=[v] * 3, cpu2=[v] * 3) for i, v in enumerate((AC, TLE) * 2)}
    return dict(specs=specs, panels=panels, cells=cells, observed=observed, samples=samples, deadlines=(1,))


class Projection(TestCase):
    def test_installed_clock_uses_the_first_ordinary_receipt_for_each_cpu(self):
        specs = study.limits.registered(study.limits.LINEAGE)
        group = dict(specs=specs, observed={}, panels={s["problem"]: {} for s in specs})
        untouched = deepcopy(group)
        frozen, seen, measured = study.model.read_model(), set(), {}
        first = {}
        for cpu in study.worker.CPUS:
            data = installed.read(cpu, "lineage")
            measured[cpu] = installed.validated_work(data, cpu, seen, "lineage")
            for row in data["rows"]:
                first.setdefault((cpu, row["request_sha256"]), row["result"])
        groups, cost = study.installed_groups(dict(one=group), measured, frozen)
        self.assertEqual(group, untouched)
        self.assertEqual(cost["receipts"], 96)
        self.assertEqual(cost["metered_cpu_ns"], sum(r["cpu_ns"] for rows in measured.values() for r in rows))
        self.assertIsNone(cost["acquisition"]["mean_over_native"])
        self.assertEqual(cost["acquisition"]["completed"], 0)
        projected = study.project(groups["one"], "installed", study.worker_clock.WORKER)
        for spec in specs:
            times = projected[spec["problem"]]["arms"]["projected"]["timings"][spec["label"]]
            for cpu, t in zip(study.worker.CPUS, times, strict=True):
                answer = study.model._simulate(first[cpu, spec["packet"]], frozen, None)
                self.assertEqual(t["estimates"][0], answer["worker_projection"]["estimated_cpu_ns"])
                self.assertEqual(len(t["estimates"]), 2)
        with self.assertRaisesRegex(Invalid, "duplicate"):
            study.installed_groups(dict(one=group, two=group), measured, frozen)
        measured[2].pop()
        with self.assertRaisesRegex(Invalid, "incomplete"):
            study.installed_groups(dict(one=group), measured, frozen)

    def test_first_worker_votes_and_meter_repeats_are_not_targets(self):
        prices = study.model.read_model()["prices"]
        g = example()
        expected = study.startup.Clock(), study.worker_clock.Clock(1_000_000, 0, 0, 0, 0)
        self.assertEqual(study.fit([g], prices), expected)
        g["cells"].clear()
        for rows in g["observed"].values():
            for row in rows:
                row["worker"] = 9_000_000
        for reports in g["samples"].values():
            reports[1] = (10**12, 1, 2, 3)
        self.assertEqual(study.fit([g], prices), expected)
        with self.assertRaisesRegex(Invalid, "duplicate"):
            study.fit([g, g], prices)
        g["samples"]["p", "gcc-a/1", 0].reverse()
        with self.assertRaisesRegex(Invalid, "training meter"):
            study.fit([g], prices)

    def test_pairing_requires_two_methods_of_one_input_and_language(self):
        for field in ("language", "problem", "input_sha256", "method"):
            g = example()
            g["specs"][1][field] = "a" if field == "method" else "other"
            with self.subTest(field=field), self.assertRaisesRegex(Invalid, "unpaired"):
                list(study.pairs(g))

    def test_censoring_keeps_limit_comparisons_and_repeat_estimates(self):
        g = example()
        for compiler in ("gcc", "rust"):
            del g["observed"]["p", f"{compiler}-b/1"]
        self.assertEqual(list(study.pairs(g)), [])
        before = deepcopy(g)
        clock = study.worker_clock.Clock(1_000_000, 0, 0, 0, 0)
        report = study.evaluate([(g, (study.startup.Clock(), clock))])
        self.assertEqual((report["cases"], report["completed"]), (4, 2))
        self.assertEqual(report["ranking"]["censored"], dict(inputs=1, problems=1))
        self.assertEqual(report["ranking"]["inputs"]["n"], 0)
        self.assertEqual(report["method_ratios"], {})
        self.assertEqual(len(report["largest_errors"]), 2)
        self.assertTrue(all(r["cpu"] == 0 and r["factor"] == 1 for r in report["largest_errors"]))
        self.assertEqual(report["repeat"]["worst"], 1_000_001)
        for cpu in study.worker.CPUS:
            counts = report["decisions"][f"projected_cpu{cpu}"]
            self.assertEqual((counts["n"], counts["correct"], counts["winners"]), (4, 4, 2))
            choice = report["submissions"]["readings"][f"projected_cpu{cpu}"]
            self.assertEqual((choice["n"], choice["correct"], choice["separated"]), (4, 4, 1))
        self.assertEqual((report["boundaries"]["one_sided"], report["boundaries"]["bracketed"]), (4, 0))
        self.assertEqual(g, before)

    def test_boundary_predictions_can_fail_while_most_deadlines_agree(self):
        g = example()
        g["deadlines"] = (1, 2, 4, 8)
        g["cells"] = {(i, ms): dict(cpu0=[v, v, v], cpu2=[v, v, v])
                      for i in range(4) for ms in g["deadlines"]
                      for v in (TLE if ms == 1 else AC,)}
        clock = study.worker_clock.Clock(1_000_000, 0, 0, 0, 0)
        report = study.evaluate([(g, (study.startup.Clock(), clock))])
        self.assertEqual(report["decisions"]["projected_cpu0"]["correct"], 14)
        self.assertEqual(report["boundaries"]["bracketed"], 4)
        self.assertEqual(report["boundaries"]["held_out"]["projected_cpu0"],
                         dict(both=2, missed_timeouts=2, false_timeouts=0, both_wrong=0))
        self.assertEqual(report["boundaries"]["held_out"]["worker_cpu0"]["both"], 4)
        self.assertEqual(report["submissions"]["readings"]["projected_cpu0"]["all_four"], 3)

    def test_largest_errors_keep_one_worst_cpu_and_compare_both_directions(self):
        def row(cpu, estimate):
            return dict(cpu=cpu, target_x2=10, worker=5, raw=5, projected=estimate)

        cases = {("p", "a"): [row(0, 10), row(2, 1)], ("p", "b"): [row(0, 20), row(2, 15)]}
        errors = study.largest_errors(cases)
        self.assertEqual([(r["label"], r["cpu"], r["factor"]) for r in errors],
                         [("a", 2, 5), ("b", 0, 4)])
        self.assertEqual(study.largest_errors({}), [])

    def test_clear_misses_include_one_cpu_ties_and_require_both_native_margins(self):
        left = [dict(raw=4, worker=4, projected=4, target_x2=8)] * 2
        right = [dict(raw=5, worker=n, projected=3, target_x2=10) for n in (5, 4)]
        self.assertEqual(study.clear_misses(left, right), ["worker", "projected"])
        right[1]["target_x2"] = 9
        self.assertEqual(study.clear_misses(left, right), [])
        right[1]["target_x2"] = 5
        self.assertEqual(study.clear_misses(left, right), [])

    def test_unseen_first_predictions_and_clear_reversal(self):
        frozen = study.model.read_model()
        full = study.startup.Clock(trial_run.WORKER_RATE, trial_run.WORKER_STARTUP_NS), study.worker_clock.WORKER
        group = study.transfer(study.limits.UNSEEN, study.trial_dispatch.CLIENTS["plus"], frozen)
        base, plus = study.unseen_results(group, full, frozen)
        for data, times, ratios, orders, winners in ((base, 55, 30, 28, 10), (plus, 57, 29, 26, 9)):
            self.assertEqual((data["cases"], data["completed"]), (72, 72))
            self.assertEqual(data["absolute"]["projected"]["within"]["130"], times)
            self.assertEqual(data["method_ratios"]["projected"]["within"]["130"], ratios)
            self.assertEqual(data["order"]["agreed"]["n"], 32)
            self.assertEqual(data["order"]["agreed"]["projected"]["both"], orders)
            self.assertEqual(data["order"]["agreed_125"]["n"], 14)
            self.assertEqual(data["order"]["agreed_125"]["projected"]["both"], 13)
            self.assertEqual(data["ranking"]["inputs"]["n"], 18)
            self.assertEqual(data["ranking"]["problems"]["n"], 3)
            for cpu in study.worker.CPUS:
                self.assertEqual(data["decisions"][f"projected_cpu{cpu}"],
                                 dict(n=558, correct=552, missed_timeouts=5, false_timeouts=1,
                                      separated=14, winners=winners))
        self.assertEqual(plus["absolute"]["raw"]["within"]["130"], 4)
        self.assertEqual((plus["boundaries"]["bracketed"], plus["boundaries"]["one_sided"]), (64, 8))
        self.assertEqual(plus["boundaries"]["held_out"]["projected_cpu0"]["both"], 59)
        self.assertEqual(plus["submissions"]["separated"], 3)
        self.assertEqual(plus["submissions"]["readings"]["projected_cpu2"]["separated"], 1)
        self.assertEqual(plus["submissions"]["readings"]["projected_cpu0"]["correct"], 88)
        self.assertEqual(base["submissions"]["readings"]["projected_cpu0"]["correct"], 89)
        self.assertEqual(plus["ranking"]["inputs"]["readings"]["projected"]["within"]["110"], 15)
        miss, = plus["clear_misses"]
        self.assertEqual((miss["problem"], miss["left"], miss["right"]),
                         ("windowmax", "gcc-deque/1048576/rising", "gcc-blocks/1048576/rising"))
        self.assertEqual(miss["wrong"], ["raw", "projected"])
        self.assertEqual(miss["times"]["projected"], [[14_470_594] * 2, [13_488_780] * 2])
        self.assertEqual(study.evaluate([(group, full)]), plus)

    def test_full_fit_and_held_out_predictions(self):
        frozen = study.model.read_model()
        groups = study.history(frozen)
        full, omitted = study.calibrate(groups, frozen)
        self.assertEqual(full[0], study.startup.Clock(trial_run.WORKER_RATE, trial_run.WORKER_STARTUP_NS))
        self.assertEqual(full[1], study.worker_clock.WORKER)
        self.assertEqual(len(omitted), 24)
        self.assertNotIn("density", omitted)
        self.assertNotIn("unseen", omitted)
        data = study.evaluate((v, omitted[k]) for k, v in groups.items())
        self.assertEqual((data["cases"], data["completed"]), (1660, 1660))
        self.assertEqual(data["absolute"]["joint"]["within"]["130"], 1021)
        self.assertEqual(data["absolute"]["projected"]["within"]["130"], 1062)
        self.assertEqual(data["method_ratios"]["projected"]["within"]["130"], 585)
        self.assertEqual(data["order"]["agreed_125"]["projected"]["both"], 438)
        self.assertEqual(data["order"]["agreed"]["projected"]["both"], 651)
        self.assertEqual(data["ranking"]["inputs"]["n"], 415)
        self.assertEqual(data["ranking"]["problems"]["n"], 55)
        choices = data["ranking"]["inputs"]["readings"]["projected"]
        self.assertEqual(choices["within"]["100"], 221)
        self.assertEqual(choices["within"]["110"], 310)
        self.assertEqual((choices["clear_correct"], choices["worst"]), (76, "opcodes/3145728/repeating"))
        self.assertEqual(data["ranking"]["problems"]["readings"]["projected"]["within"]["100"], 31)
        self.assertEqual(data["ranking"]["comparisons"]["methods"]["readings"]["projected"]["clear"], 438)
        self.assertEqual((data["boundaries"]["bracketed"], data["boundaries"]["one_sided"]), (1130, 530))
        grids = data["submissions"]
        self.assertEqual((grids["grids"], grids["stable"], grids["separated"]), (440, 391, 71))
        for name, misses in (("worker", 9), ("raw", 8), ("projected", 8)):
            self.assertEqual(sum(name in item["wrong"] for item in data["clear_misses"]), misses)
        for cpu in study.worker.CPUS:
            counts = data["decisions"][f"projected_cpu{cpu}"]
            self.assertEqual(counts, dict(n=12894, correct=12675, missed_timeouts=94, false_timeouts=125,
                                          separated=385, winners=314))
            self.assertEqual(data["boundaries"]["held_out"][f"projected_cpu{cpu}"]["both"], 953)
            self.assertEqual(grids["readings"][f"projected_cpu{cpu}"],
                             dict(n=1698, correct=1646, missed_timeouts=46, false_timeouts=6,
                                  all_four=362, separated=51,
                                  peak_bounds=dict(n=71, ordered=71, maximum=60, monotone=64)))
        self.assertEqual(data["largest_errors"][0]["label"], "rust-trie/262144/wide")
        ordinary = study.installed_history(groups, full, omitted, frozen)
        self.assertEqual(ordinary["receipts"], 6640)
        self.assertEqual(ordinary["metered_cpu_ns"], 543_158_344_000)
        self.assertEqual(ordinary["acquisition"]["completed"], 3320)
        self.assertEqual(ordinary["acquisition"]["both_ns"], ordinary["metered_cpu_ns"])
        cv = ordinary["cross_validation"]
        self.assertEqual(cv["absolute"]["worker"], data["absolute"]["worker"])
        self.assertEqual(cv["absolute"]["raw"]["within"]["130"], 444)
        self.assertEqual(cv["absolute"]["projected"]["within"]["130"], 933)
        self.assertEqual(cv["method_ratios"]["projected"]["within"]["130"], 520)
        self.assertEqual(cv["order"]["agreed_125"]["projected"]["both"], 422)
        self.assertEqual(cv["submissions"]["readings"]["projected_cpu0"]["separated"], 29)
        self.assertEqual(ordinary["fitted"]["absolute"]["projected"]["within"]["130"], 958)
        error = cv["largest_errors"][0]
        self.assertEqual((error["problem"], error["label"], error["cpu"]), ("readcalls", "gcc-byte/131089", 2))
        self.assertEqual((error["target_x2"], error["projected"]), (193_194_000, 2_412_875))
        self.assertEqual(error["factor"], cv["absolute"]["projected"]["worst"])
        density = study.transfer(study.limits.DENSITY, study.phase_replay.WRITEBACK.candidate, frozen)
        study.startup.disjoint([*groups.values(), density])
        held = study.evaluate([(density, full)])
        self.assertEqual(held["cases"], 48)
        self.assertEqual(held["absolute"]["joint"]["within"]["130"], 32)
        policies = study.page_policies(density, full)
        self.assertEqual(set(policies), {"default", "small"})
        for result in policies.values():
            self.assertEqual(result["repeat"], held["repeat"])
            self.assertEqual(result["cases"], held["cases"])
        self.assertNotEqual(policies["default"]["decisions"], policies["small"]["decisions"])
