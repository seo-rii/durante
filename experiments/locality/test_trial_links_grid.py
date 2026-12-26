"""Bind both new worker schedules and the direct clients to the same bytes."""
from unittest import TestCase

from . import (default_model as model, trial_limits, trial_links_grid as study,
               trial_ready as worker, trial_v15r1 as original)
from collect import Invalid


class LinksAndGrid(TestCase):
    def test_all_builds_and_inputs_are_new(self):
        self.assertEqual(study.registrations(), dict(previous_cases=2562, cases=64, binaries=8, inputs=16))
        self.assertEqual(study.BATCH.deadlines, (2, 4, 8, 16, 32, 64, 128, 256))
        self.assertEqual(set(study.BATCH.studies), {"unlinking", "solidtiles"})
        self.assertTrue(set(study.GROUPS).isdisjoint(original.GROUPS))
        self.assertEqual(model.fingerprint(study.cases()), study.DIRECT)

    def test_all_fixed_limits_and_reversed_method_orders(self):
        specs = trial_limits.registered(study.BATCH)
        native, metered = study.GROUPS
        self.assertEqual(len(specs), 64)
        self.assertEqual(len({digest for s in specs for digest in s["fixed"]}), 512)
        self.assertEqual(set(s["case"] for s in specs), {case["name"] for case in study.cases()})
        reverse = [specs[i ^ 1] for i in range(len(specs))]
        for cpu in (0, 2):
            self.assertEqual(worker.schedule(native, cpu), specs)
            self.assertEqual(worker.schedule(metered, cpu), reverse + specs if cpu else specs + reverse)
            with self.assertRaises(Invalid):
                worker.checked(worker.read("reuse", cpu), metered, cpu, set())
            # Native receipts also validate stdout before comparing the packet list.
            with self.assertRaisesRegex(ValueError, "wrong accepted result|different fixed requests"):
                worker.checked(worker.read("reuse-native", cpu), native, cpu, set())
        for group, cpu in (("links-grid", 0.0), ("links-grid-native", False), ("links-grid", 1),
                           ("unknown", 0), ("links-grid-repeated", 2)):
            with self.assertRaises(Invalid):
                worker.schedule(group, cpu)
