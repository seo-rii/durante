"""Check every measured cost and the native controls used to separate short inputs."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_opcode_cost as study, trial_stride_pairs
from collect import Invalid


class OpcodeCost(TestCase):
    def test_rounds_and_bands_reconcile_for_both_arms(self):
        report = study.score()
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["clients"]["base"], trial_stride_pairs.CLIENTS["plus"])
        self.assertEqual(report["metered_launches"] + report["native_controls"], 6144)
        costs = report["comparisons"]
        both = costs["overall"]["combined"]
        self.assertEqual(both["overall"]["cpu_ns"], dict(base=105_233_796_000, plus=105_551_236_000))
        self.assertFalse(both["accepted"])
        self.assertLess(both["interval"][0], 1)
        self.assertGreater(both["interval"][1], 1)
        for source, decisions in (("within", 5), ("between", 3)):
            self.assertEqual(both[source]["pairs"], 1024)
            self.assertEqual(both[source]["different_decisions"], decisions)
        bands = both["native_bands"]
        self.assertEqual(bands["up_to_4_ms"]["count"], 54)
        self.assertEqual(sum(r["native_runs"] for r in bands.values()), report["native_controls"])
        for field in ("cpu_ns", "user_us", "system_us"):
            for arm in study.CLIENTS:
                total = both["overall"][field][arm]
                self.assertEqual(total, sum(r[field][arm] for r in bands.values()))
                self.assertEqual(total, sum(costs[k]["combined"]["overall"][field][arm] for k in study.GROUPS))
                self.assertEqual(total, sum(costs["overall"][k]["overall"][field][arm] for k in ("first", "second")))
                self.assertEqual(total, sum(v[field][arm] for v in both["cores"].values()))

    def test_reject_missing_reused_or_misassigned_captures(self):
        data = study.trial_counters.pinned(study.ARCHIVE, study.PIN)
        a, b = study.GROUPS
        first, second = data[a]
        for groups, cpus in (((a, a), study.CPUS), (study.GROUPS, (4, 4)), (study.GROUPS, (1, 3))):
            with self.subTest(groups=groups, cpus=cpus), self.assertRaises(Invalid):
                study.cost.checked_groups(data, trial_stride_pairs, groups, study.CLIENTS, cpus)
        with self.assertRaises(Invalid):
            study.checked({a: data[a]})
        for bad in ([first], [first, first], [first[::-1], second], data[b]):
            with patch.dict(data, {a: bad}), self.assertRaises(Invalid):
                study.checked(data)
        with patch.dict(data, {a: [second, first]}), patch.object(
                study.trial_counters.revision, "read", return_value=data), self.assertRaisesRegex(Invalid, "archive"):
            study.score()
