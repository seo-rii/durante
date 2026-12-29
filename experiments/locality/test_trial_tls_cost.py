"""Check the TLS store comparison against the two original CPU orders and all deadlines."""
from unittest import TestCase
from unittest.mock import patch

from . import revision, trial_opcode_cost, trial_stride_pairs, trial_tls_cost as study
from collect import Invalid


class CallbackStores(TestCase):
    def test_pooled_saving_is_too_small_on_one_cpu_and_not_decision_stable(self):
        report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["clients"]["base"], trial_stride_pairs.CLIENTS["plus"])
        self.assertEqual(report["cpus"], (1, 3))
        self.assertEqual((report["cases"], report["metered_launches"], report["native_controls"]),
                         (128, 2048, 4096))
        reports = report["comparisons"]
        runs = reports["overall"]
        self.assertTrue(all(not r["accepted"] for r in runs.values()))
        self.assertGreater(runs["second"]["interval"][1], 1)
        both = runs["combined"]
        self.assertEqual(both["overall"]["cpu_ns"], dict(base=110_798_105_000, plus=109_762_282_000))
        self.assertLess(both["interval"][1], 1)
        self.assertGreater(both["cores"][1]["total"], 0.99)
        self.assertLess(both["cores"][3]["total"], 0.99)
        bands = both["native_bands"]
        self.assertEqual(bands["up_to_4_ms"]["count"], 50)
        self.assertGreater(bands["up_to_4_ms"]["interval"][1], 1)
        self.assertEqual(sum(r["native_runs"] for r in bands.values()), report["native_controls"])
        for comparison in ("within", "between"):
            self.assertEqual(both[comparison]["pairs"], 1024)
            self.assertEqual(both[comparison]["different_decisions"], 4)
            for group, count in (("price-flow", 4), ("depot-zone", 0)):
                self.assertEqual(reports[group]["combined"][comparison]["different_decisions"], count)

    def test_same_inputs_do_not_permit_other_libraries_or_cpu_orders(self):
        data = study.trial_counters.pinned(study.ARCHIVE, study.PIN)
        for clients, cpus in ((trial_opcode_cost.CLIENTS, study.CPUS), (study.CLIENTS, study.CPUS[::-1])):
            with self.assertRaises(Invalid):
                study.cost.checked_groups(data, trial_stride_pairs, study.GROUPS, clients, cpus)
        first = study.GROUPS[0]
        altered = {**data, first: data[first][::-1]}
        with patch.object(revision, "read", return_value=altered), self.assertRaisesRegex(Invalid, "archive"):
            study.score()
