"""Pair the two row estimators without treating direct runs as worker reports."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_origins as origin
from collect import Invalid


class OriginComparison(TestCase):
    def test_unequal_cpus_and_repeated_estimates(self):
        def samples(x, y, a, b):
            return [dict(worker_ns=value, activity=dict(load_delay_x4=charge))
                    for value, charge in ((x, a), (y, b))]

        groups = {cpu: {"changed": dict(base=samples(100, 1, 7, 8), plus=samples(110, 999, 9, 11)),
                        "overlap": dict(base=samples(120, 1, 8, 9), plus=samples(115, 2, 9, 10))}
                  for cpu in origin.PANEL.cpus}
        groups[3]["changed"]["plus"][0]["worker_ns"] = 131
        result = origin.timing(groups, {"changed": 400, "overlap": 400})
        self.assertEqual(result["worst"], dict(base="overlap", plus="changed"))
        self.assertEqual(result["arms"]["base"]["within"]["130"], 2)
        self.assertEqual(result["arms"]["plus"]["within"]["130"], 1)
        self.assertEqual(len(result["disjoint"]), 1)
        changed, = result["disjoint"]
        self.assertEqual(changed["case"], "changed")
        self.assertEqual(changed["worker_ns"]["plus"], [110, 999, 131, 999])

    def test_unanimous_changes_exclude_mixed_votes_and_borderline_repeats(self):
        def pair(x, y):
            return [dict(worker_ns=v) for v in (x, y)]

        a, b = 1_000_000, 1_000_001
        groups = {cpu: {name: dict(base=pair(a, a), plus=pair(b, b))
                        for name in ("miss", "false", "mixed", "split")} for cpu in origin.PANEL.cpus}
        groups[3]["split"]["plus"] = pair(a, b)
        limits = {("miss", 1): origin.entry.votes.TLE, ("false", 1): origin.entry.votes.AC,
                  ("mixed", 1): None, ("split", 1): origin.entry.votes.TLE}
        result = origin.repeat_decisions(groups, limits)
        self.assertEqual((result["corrected"], result["regressed"]), (1, 1))
        self.assertEqual(result["correct_counts"][0][3], 1)
        self.assertEqual(sum(map(sum, result["correct_counts"])), 3)
        self.assertEqual({r["case"] for r in result["stable"]}, {"miss", "false"})

    def test_clients_cannot_be_exchanged_between_experiments(self):
        entry = origin.entry
        self.assertEqual(origin.CLIENTS["base"], entry.CLIENTS["base"])
        self.assertNotEqual(origin.CLIENTS["plus"], entry.CLIENTS["plus"])
        for cpu in (False, 1, 2, 3.0):
            with self.assertRaises(Invalid):
                origin.read(cpu)
        with patch.dict(origin.PINS, {0: "0" * 64}), self.assertRaises(Invalid):
            origin.read(0)
        with self.assertRaisesRegex(Invalid, "protocol"):
            entry.checked(origin.read(0), 0, entry.cases(), origin.model.read_model())

    def test_replay_checks_all_four_predictions_per_settled_limit(self):
        result = origin.score()
        self.assertEqual(result["launches"], 15_712)
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(set(result["cpus"]), {0, 3})
        self.assertEqual(sum(map(sum, result["repeats"]["correct_counts"])), 14_014)
        for report in result["cpus"].values():
            self.assertEqual(len(report["problems"]), 64)
            self.assertEqual(report["screen"]["cases"], 24)
            self.assertEqual(report["remaining"]["cases"], 1940)
            self.assertEqual(report["decisions"]["excluded"], 418)
            for arm in origin.CLIENTS:
                self.assertEqual(report["decisions"][arm]["n"], 14_014)
                self.assertEqual(result["timing"]["arms"][arm]["n"], 1804)
