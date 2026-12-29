"""Check per-build deadline coverage and preserve launch order on both CPUs."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from . import trial_repeated_control as study
from collect import Invalid


class RepeatedControl(TestCase):
    def test_equality_is_on_time_and_repetitions_stay_aligned_across_inputs(self):
        a, b = "walk/gcc/1/a", "walk/gcc/2/b"
        equal, late = 2_000_000, 2_000_001
        before = {a: [equal, late, equal, equal], b: [late, equal, equal, equal]}
        after = {a: [late, equal, equal, equal], b: before[b]}
        votes = {(n, ms): None for n in (a, b) for ms in (8, 2)}
        report = study.repeat(before, after, votes)
        self.assertEqual(report, study.trial_uniform_results.repeat(before, after, (2, 8)))
        self.assertEqual(report["input_limits"], dict(cells=4, changes=[
            dict(case=a, ms=2, before=[False, True, False, False], after=[True, False, False, False])]))
        self.assertEqual(report["submissions"], dict(cells=2, changes=[
            dict(case="walk/gcc", ms=2, before=[True, True, False, False], after=[True, False, False, False])]))

    def test_each_build_uses_only_its_own_deadlines(self):
        a, b, c, d = "a/gcc/1", "a/gcc/2", "a/rust/1", "z/gcc/1"
        before = {name: [1_000_000] * 4 for name in (a, b, c, d)}
        after = {name: [5_000_000] * 4 for name in before}
        votes = {(d, 4): None, (a, 8): None, (b, 2): None, (c, 8): None, (a, 2): None, (b, 8): None}
        report = study.repeat(before, after, votes)
        self.assertEqual(report["cases"], 4)
        self.assertEqual([r["case"] for r in report["estimates"]], [a, b, c, d])
        self.assertEqual(report["input_limits"]["cells"], 6)
        self.assertEqual(report["submissions"]["cells"], 4)
        self.assertEqual([(r["case"], r["ms"]) for r in report["input_limits"]["changes"]],
                         [(a, 2), (b, 2), (d, 4)])
        self.assertEqual([(r["case"], r["ms"]) for r in report["submissions"]["changes"]],
                         [("a/gcc", 2), ("z/gcc", 4)])
        self.assertEqual(study.repeat(before, after, dict(reversed(votes.items()))), report)

    def test_reject_missing_extra_and_conflicting_deadlines_and_bad_readings(self):
        a, b = "walk/build/1", "walk/build/2"
        old = {a: [1] * 4, b: [2] * 4}
        votes = {(a, 2): None, (b, 2): None}
        for bad in ({}, {(a, 2): None}, {**votes, ("other/build/c", 2): None}, {**votes, (a, 4): None},
                    {**votes, a: None}, [*votes, (b, 2)], *({**votes, (a, ms): None} for ms in (0, -1, True, 3.0))):
            with self.subTest(votes=bad), self.assertRaises(Invalid):
                study.repeat(old, old, bad)
        for new in ({a: [1] * 4}, {**old, b: [1] * 3}, {**old, b: [1, 2, 0, 4]}, {**old, b: [True] * 4}):
            with self.subTest(readings=new), self.assertRaises(Invalid):
                study.repeat(old, new, votes)
        with self.assertRaises(Invalid):
            study.repeat({}, {}, {})


class ReadControl(TestCase):
    def setUp(self):
        clients = dict(base="old", plus="new")
        self.panel = study.entry.Panel(clients, cpus=(4, 6))
        self.source = SimpleNamespace(CLIENTS=clients, PANELS=dict(a=self.panel, b=self.panel),
                                      cases=lambda key: [dict(name=key + "/build/input")],
                                      read=Mock(side_effect=lambda key, cpu: (key, cpu)))
        self.enterContext(patch.object(study.model, "read_model", return_value="frozen"))
        self.checked = self.enterContext(patch.object(study.entry, "checked"))

    def test_read_both_arms_in_cpu_then_launch_order(self):
        def checked(packet, cpu, specs, frozen, panel):
            self.assertEqual((packet, frozen, panel), ((specs[0]["name"][0], cpu), "frozen", self.panel))
            return {specs[0]["name"]: dict(base=[dict(worker_ns=cpu + n) for n in (2, 1)],
                                           plus=[dict(worker_ns=cpu + n) for n in (20, 10)])}

        self.checked.side_effect = checked
        for arm, expected in (("base", [6, 5, 8, 7]), ("plus", [24, 14, 26, 16])):
            with self.subTest(arm=arm):
                self.source.read.reset_mock()
                rows = study.read(self.source, ("b", "a"), arm)
                self.assertEqual(rows, {"a/build/input": expected, "b/build/input": expected})
                self.assertEqual(self.source.read.call_args_list,
                                 [call("b", 4), call("b", 6), call("a", 4), call("a", 6)])

    def test_reject_unregistered_and_duplicate_schedules_or_other_clients(self):
        for keys, arm in (((), "base"), (("a", "a"), "base"), (("other",), "base"), (("a",), "native")):
            with self.subTest(keys=keys, arm=arm), self.assertRaises(Invalid):
                study.read(self.source, keys, arm)
        for wrong in (dict(cpus=(6, 4)), dict(cpus=(4.0, 6)), dict(clients=dict(base="old", plus="other"))):
            self.source.PANELS["a"] = replace(self.panel, **wrong)
            with self.subTest(wrong=wrong), self.assertRaises(Invalid):
                study.read(self.source, ("a",), "base")
        self.source.read.assert_not_called()

    def test_reading_counts_and_case_identity_are_checked_on_both_cpus(self):
        name = "a/build/input"
        good = {name: dict(plus=[dict(worker_ns=1), dict(worker_ns=2)])}
        for bad in ({}, {name: {}}, {name: dict(plus=[dict(worker_ns=1)])},
                    {name: dict(plus=[dict(worker_ns=True)] * 2)}, {**good, "extra": good[name]}):
            self.checked.side_effect = [good, bad]
            with self.subTest(bad=bad), self.assertRaises(Invalid):
                study.read(self.source, ("a",), "plus")
        for keys, n in ((("a",), 2), (("a", "b"), 1)):
            self.source.cases = lambda key: [dict(name=name)] * n
            self.checked.side_effect = [good, good]
            with self.assertRaisesRegex(Invalid, "duplicate"):
                study.read(self.source, keys, "plus")
