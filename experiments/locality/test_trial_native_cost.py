"""Check CPU totals, per-run costs and equally weighted case medians."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from . import trial_native_cost as study
from collect import Invalid


A, B, C = "p/gcc/a", "p/gcc/b", "q/rust/c"
CASES = {
    A: dict(before_ns=52, after_ns=84, base_ns=102, plus_ns=68),
    B: dict(before_ns=144, after_ns=176, base_ns=160, plus_ns=80),
    C: dict(before_ns=400, after_ns=400, base_ns=1200, plus_ns=800),
}


def groups():
    def runs(native, base, plus):
        return dict(native=native, base=[dict(cpu_ns=t) for t in base], plus=[dict(cpu_ns=t) for t in plus])

    # The second CPU reports the same inputs in a different order.
    return {
        0: {A: runs(list(range(1, 9)), (21, 24), (13, 17)),
            B: runs([11] * 4 + [9] * 4, (12, 18), (13, 27)),
            C: runs([40] * 4 + [30] * 4, (225, 175), (210, 190))},
        2: {C: runs([60] * 4 + [70] * 4, (350, 450), (170, 230)),
            A: runs(list(range(9, 17)), (31, 26), (15, 23)),
            B: runs([25] * 4 + [35] * 4, (58, 72), (17, 23))},
    }


class NativeCost(TestCase):
    def test_all_runs_contribute_to_their_input_and_control_half(self):
        cases = study.measurements(groups())
        self.assertEqual(cases.keys(), CASES.keys())
        for name, expected in CASES.items():
            self.assertEqual({k: cases[name][k] for k in expected}, expected)

    def test_total_cost_uses_run_means_and_median_counts_each_case_once(self):
        report = study.summarize(CASES)
        self.assertEqual((report["cases"], report["native_runs"], report["runs_per_client"]), (3, 48, 12))
        self.assertEqual(report["native_cpu_ns"], 1256)
        self.assertAlmostEqual(report["after_over_before"], 660 / 596)
        # Individual ratios are (3, 2, 6) for base and (2, 1, 4) for plus.
        for arm, total, middle in (("base", 1462, 3), ("plus", 948, 2)):
            client = report["clients"][arm]
            self.assertEqual(client["cpu_ns"], total)
            self.assertAlmostEqual(client["over_native"], (total / 12) / (1256 / 48))
            self.assertEqual(client["median_case_ratio"], middle)
            self.assertAlmostEqual(client["extra_ns_per_run"], total / 12 - 1256 / 48)
        pair = study.summarize({A: CASES[A], C: CASES[C]})
        self.assertEqual(pair["clients"]["base"]["median_case_ratio"], 4.5)

    def test_requires_two_cpus_with_the_same_nonempty_case_names(self):
        left, right = groups().values()
        renamed = right.copy()
        renamed["p/gcc/d"] = renamed.pop(B)
        for bad in ({}, {0: left}, {0: left, 1: right, 2: right}, {0: {}, 2: {}},
                    {0: left, 2: renamed}, {0: left, 2: None}, {False: left, 2: right}, {-1: left, 2: right}):
            with self.subTest(cpus=list(bad)), self.assertRaises(Invalid):
                study.measurements(bad)

    def test_user_and_system_costs_match_the_run_counts_and_totals(self):
        totals = study.summarize({A: dict(before_ns=72_000, after_ns=88_000, base_ns=120_000, plus_ns=80_000)})
        rows = [("native", 9, 0)] * 8 + [("native", 8, 3)] * 8 + [("base", 10, 20), ("plus", 14, 6)] * 4
        parts = study.breakdown(iter(rows), totals)
        self.assertEqual(parts["native"]["system_ns_per_run"], 1500)
        self.assertEqual(parts["native"]["user_ns"], 136_000)
        self.assertAlmostEqual(parts["base"]["system_fraction"], 2 / 3)
        self.assertEqual(parts["plus"]["user_ns_per_run"], 14_000)
        self.assertEqual(parts["plus"]["system_ns"], 24_000)
        for first in ([], [("native", 5, 2)], [("native", 6, 4)], [("native", -1, 10)],
                      [("native", 8, True)], [("base", 9, 0)], [("other", 9, 0)],
                      [("native", 4, 1), ("native", 4, 0)]):
            with self.subTest(first=first), self.assertRaises(Invalid):
                study.breakdown(first + rows[1:], totals)

    def test_missing_arms_and_wrong_run_counts_are_rejected(self):
        for field in ("native", "base", "plus"):
            row = groups()[2][B]
            runs = row.pop(field)
            for replacement in ({}, {field: runs[:-1]}, {field: runs + runs[:1]}):
                data = groups()
                data[2][B] = row | replacement
                with self.subTest(field=field, count=len(replacement.get(field, []))), self.assertRaises(Invalid):
                    study.measurements(data)

    def test_each_native_and_metered_duration_must_be_a_positive_integer(self):
        invalid = [True, 0, -1, 1.5, None]
        for field in ("native", "base", "plus"):
            samples = invalid if field == "native" else [{}] + [dict(cpu_ns=t) for t in invalid]
            for bad in samples:
                data = groups()
                data[2][B][field][-1] = bad
                with self.subTest(field=field, value=bad), self.assertRaises(Invalid):
                    study.measurements(data)

    def test_empty_or_incomplete_totals_cannot_be_summarized(self):
        with self.assertRaises(Invalid):
            study.summarize({})
        for field in CASES[B]:
            row = CASES[B].copy()
            del row[field]
            for bad in ({}, {field: True}, {field: 0}, {field: -1}):
                with self.subTest(field=field, replacement=bad), self.assertRaises(Invalid):
                    study.summarize({A: CASES[A], B: row | bad})


class ReadyCost(TestCase):
    def setUp(self):
        from . import trial_ready_clients as ready

        self.source = SimpleNamespace(CLIENTS=ready.CLIENTS, PANELS=ready.PANELS.copy(), cases=ready.cases,
                                      read=self.capture)

    def capture(self, key, cpu):
        # Keep the real case names. Supply known durations at and just above both cutoffs.
        rows, checked = [], {}
        for i, spec in enumerate(self.source.cases(key)):
            name = spec["name"]
            us = (4000, 4001, 16000, 16001)[i % 4]
            checked[name] = {}
            for arm, count, duration in (("native", 8, us), ("base", 2, 2 * us), ("plus", 2, 3 * us)):
                row = dict(case=name, arm=arm, user_us=duration - cpu, system_us=cpu, cpu_ns=duration * 1000)
                rows.extend([row] * count)
                checked[name][arm] = [row["cpu_ns"] if arm == "native" else row] * count
        return dict(meta=dict(kernel="test", machine="test"), rows=rows, checked=checked)

    def report(self):
        with patch.object(study.entry, "checked", side_effect=lambda data, *_: data["checked"]):
            return study.ready_score(self.source)

    def test_all_five_schedules_use_the_same_pair_and_both_cpu_orders(self):
        report = self.report()
        self.assertEqual(report["cpus"], (4, 6))
        self.assertEqual(report["without_controls"], {})
        self.assertEqual(tuple(report["schedules"]), ("links-grid", "routing-sum", "owner-span",
                                                     "ids-steps", "join-pairs"))
        self.assertEqual(len(report["by_problem"]), 10)
        totals = report["overall"]
        self.assertEqual((totals["cases"], totals["native_runs"], totals["runs_per_client"]), (320, 5120, 1280))
        self.assertEqual(totals["clients"]["base"]["over_native"], 2)
        self.assertEqual(totals["clients"]["plus"]["over_native"], 3)
        self.assertEqual(totals["cpu_components"]["native"]["system_ns_per_run"], 5000)
        self.assertEqual({k: v["cases"] for k, v in report["by_native_mean"].items()},
                         {"up_to_4_ms": 80, "over_4_to_16_ms": 160, "over_16_ms": 80})

    def test_schedule_and_client_changes_fail_before_reading_any_capture(self):
        self.source.read = Mock(side_effect=AssertionError("unexpected capture"))
        panels = self.source.PANELS
        first = panels["links-grid"]
        for wrong in (dict(list(panels.items())[1:]), panels | {"extra": first}, dict(reversed(panels.items())),
                      panels | {"links-grid": replace(first, cpus=(6, 4))},
                      panels | {"join-pairs": first}, panels | {"links-grid": replace(first, native_each_side=0)}):
            with patch.object(self.source, "PANELS", wrong), self.assertRaises(Invalid):
                study.ready_score(self.source)
        with patch.object(self.source, "CLIENTS", dict(base="other", plus="other")), self.assertRaises(Invalid):
            study.ready_score(self.source)

    def test_case_names_cannot_repeat_across_schedules(self):
        with patch.object(self.source, "read", side_effect=lambda key, cpu: self.capture("links-grid", cpu)), \
             self.assertRaisesRegex(Invalid, "duplicate native control case"):
            self.report()
