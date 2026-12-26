"""Run both clocks on all registered inputs in opposite orders."""
from dataclasses import replace
from unittest import TestCase

from . import default_model as model, trial_entry as entry, trial_gather_pairs as study
from collect import Invalid


class GatherSchedules(TestCase):
    def test_earlier_schedules_change_only_the_client_pair(self):
        old = study.previous
        self.assertEqual(study.CLIENTS["base"], old.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], old.CLIENTS.values())
        self.assertEqual(study.PANELS.keys(), {*old.PANELS, study.NEW})
        names = set()
        for key, panel in old.PANELS.items():
            self.assertEqual(study.PANELS[key], replace(panel, clients=study.CLIENTS))
            cases = study.cases(key)
            self.assertEqual(model.fingerprint(cases), panel.registration)
            self.assertTrue(names.isdisjoint(row["name"] for row in cases))
            names.update(row["name"] for row in cases)
        self.assertEqual(len(names), 2444)
        self.assertTrue(names.isdisjoint(row["name"] for row in study.cases(study.NEW)))
        with self.assertRaisesRegex(Invalid, "repeated"):
            old.extend(study.PANELS, study.CLIENTS, study.fresh)
        with self.assertRaises(Invalid):
            study.cases("routing-sum-native")

    def test_registration_and_native_control_order(self):
        panel = study.PANELS[study.NEW]
        self.assertEqual((panel.cpus, panel.native_each_side), ((1, 3), 4))
        self.assertEqual(panel.clients, study.CLIENTS)
        cases = study.cases(study.NEW)
        self.assertEqual(model.fingerprint(cases), panel.registration)
        self.assertEqual(panel.prepare.keywords["batch"], study.fresh.BATCH)
        left, right = [list(entry.schedule(cases, cpu, panel)) for cpu in panel.cpus]
        self.assertEqual(len(left), 64)
        self.assertEqual({s["name"] for s, _ in left}, {s["name"] for s in cases})
        native = ("native",) * 4
        for (spec, first), (other, second) in zip(left, reversed(right), strict=True):
            self.assertEqual(spec, other)
            a, b = first[4:6]
            self.assertEqual({a, b}, set(study.CLIENTS))
            self.assertEqual(first, (*native, a, b, b, a, *native))
            self.assertEqual(second, (*native, b, a, a, b, *native))
