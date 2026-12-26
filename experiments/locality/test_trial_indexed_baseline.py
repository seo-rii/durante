"""Keep the direct cost comparison independent of the worker used for judging votes."""
from collections import Counter
from dataclasses import replace
from unittest import TestCase

from . import default_model as model, trial_entry as entry, trial_indexed_baseline as study
from collect import Invalid


class InstalledComparison(TestCase):
    def test_direct_baseline_has_its_own_two_recordings_per_schedule(self):
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        self.assertEqual(len({pin for pair in study.PINS.values() for pin in pair.values()}), 18)
        for name, panel in study.PANELS.items():
            self.assertEqual(set(study.PINS[name]), set(panel.cpus))
        for key, cpu in (("owner-span", 0), ("paired", 1), ("operands", 3), ("reuse", False)):
            with self.subTest(key=key, cpu=cpu), self.assertRaises(Invalid):
                study.read(key, cpu)

    def test_the_complete_nine_schedules_use_opposite_cpu_orders(self):
        self.assertEqual(study.CLIENTS, dict(base=model.R1_CLIENT, plus=study.trial_indexed_pairs.CLIENTS["plus"]))
        self.assertNotEqual(study.CLIENTS["base"], study.CLIENTS["plus"])
        self.assertEqual(study.PANELS.keys(), study.saved.PANELS.keys())
        self.assertTrue(study.PANELS.keys().isdisjoint(study.trial_indexed_pairs.PANELS))
        names, launches = set(), Counter()
        for key, panel in study.PANELS.items():
            self.assertEqual(panel, replace(study.saved.PANELS[key], clients=study.CLIENTS, cpus=(0, 2)))
            cases = study.cases(key)
            self.assertEqual(model.fingerprint(cases), panel.registration)
            left, right = [list(entry.schedule(cases, cpu, panel)) for cpu in panel.cpus]
            for (first, a), (second, b) in zip(left, reversed(right), strict=True):
                self.assertEqual(first, second)
                self.assertNotIn(first["name"], names)
                names.add(first["name"])
                self.assertEqual(b, tuple({"plus": "base", "base": "plus", "native": "native"}[s] for s in a))
                launches.update(a)
                launches.update(b)
        self.assertEqual(len(names), 2380)
        self.assertEqual(launches, {"base": 9520, "plus": 9520, "native": 6656})
        with self.assertRaises(Invalid):
            study.cases("owner-span")
