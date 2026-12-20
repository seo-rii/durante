"""Keep the earlier inputs and the unseen controls separate."""
from dataclasses import replace
from unittest import TestCase

from . import default_model as model, trial_saved_update as study
from collect import Invalid


class SavedSchedule(TestCase):
    def test_registered_transfer_and_previous_inputs(self):
        self.assertEqual(study.registrations(), dict(previous_cases=2498, cases=64, binaries=8, inputs=16))
        self.assertEqual(study.CLIENTS["base"], study.previous.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], study.previous.CLIENTS.values())
        self.assertEqual(study.PANELS.keys(), {*study.previous.PANELS, "reuse"})
        earlier = set()
        for key, source in study.previous.PANELS.items():
            with self.subTest(key=key):
                panel = study.PANELS[key]
                self.assertEqual(panel, replace(source, clients=study.CLIENTS))
                specs = study.cases(key)
                self.assertEqual(model.fingerprint(specs), panel.registration)
                earlier.update(s["name"] for s in specs)
        self.assertEqual(len(earlier), 2316)
        panel = study.PANELS["reuse"]
        self.assertEqual((panel.cpus, panel.native_each_side), ((1, 3), 4))
        self.assertEqual(panel.clients, study.CLIENTS)
        specs = study.cases("reuse")
        self.assertEqual(model.fingerprint(specs), panel.registration)
        self.assertTrue(earlier.isdisjoint(s["name"] for s in specs))
        self.assertEqual({s["name"].split("/")[0] for s in specs}, {"recency", "subsetweights"})

    def test_unregistered_group_or_cpu(self):
        for key in ("reuse-native", "address", "motion"):
            with self.subTest(key=key), self.assertRaises(Invalid):
                study.cases(key)
            with self.subTest(key=key), self.assertRaises(Invalid):
                study.read(key, 1)
        for cpu in (True, 0, 2, 1.0):
            with self.subTest(cpu=cpu), self.assertRaises(Invalid):
                study.read("reuse", cpu)
