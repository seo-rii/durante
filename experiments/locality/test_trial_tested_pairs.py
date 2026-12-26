"""Keep the candidate, previous schedules and new comparison fixed."""
from dataclasses import replace
from unittest import TestCase

from . import default_model as model, trial_entry as entry, trial_tested_pairs as study
from collect import Invalid


class TestedPairSchedules(TestCase):
    def test_preceding_cohorts_keep_their_cases_and_controls(self):
        self.assertEqual(study.CLIENTS["base"], study.previous.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], study.previous.CLIENTS.values())
        self.assertEqual(study.PANELS.keys(), {*study.previous.PANELS, study.NEW})
        earlier = set()
        for key, source in study.previous.PANELS.items():
            panel = study.PANELS[key]
            self.assertEqual(panel, replace(source, clients=study.CLIENTS))
            specs = study.cases(key)
            self.assertEqual(model.fingerprint(specs), panel.registration)
            self.assertTrue(earlier.isdisjoint(s["name"] for s in specs))
            earlier.update(s["name"] for s in specs)
        self.assertEqual(len(earlier), 2380)
        self.assertTrue(earlier.isdisjoint(s["name"] for s in study.cases(study.NEW)))
        with self.assertRaises(Invalid):
            study.cases("links-grid-native")

    def test_new_inputs_have_both_orders_and_native_controls(self):
        panel = study.PANELS[study.NEW]
        self.assertEqual((panel.cpus, panel.native_each_side), ((1, 3), 4))
        self.assertEqual(panel.clients, study.CLIENTS)
        specs = study.cases(study.NEW)
        self.assertEqual(model.fingerprint(specs), panel.registration)
        self.assertEqual(len(specs), 64)
        left, right = [list(entry.schedule(specs, cpu, panel)) for cpu in panel.cpus]
        self.assertEqual(len(left), len(specs))
        self.assertEqual({s["name"] for s, _ in left}, {s["name"] for s in specs})
        native = ("native",) * 4
        for (s, first), (t, second) in zip(left, reversed(right), strict=True):
            self.assertEqual(s, t)
            a, b = first[4:6]
            self.assertEqual({a, b}, set(study.CLIENTS))
            self.assertEqual(first, (*native, a, b, b, a, *native))
            self.assertEqual(second, (*native, b, a, a, b, *native))
