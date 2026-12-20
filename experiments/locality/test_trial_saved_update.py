"""Keep the earlier inputs and the unseen controls separate."""
from dataclasses import replace
from unittest import TestCase

from . import default_model as model, trial_saved_update as study
from collect import Invalid


class SavedSchedule(TestCase):
    def test_both_orders_of_every_direct_run(self):
        hosts, names = set(), set()
        launches = metered = 0
        frozen = model.read_model()
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        for key, panel in study.PANELS.items():
            specs = study.cases(key)
            self.assertEqual(panel.cpus, (1, 3))
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            self.assertTrue(names.isdisjoint(s["name"] for s in specs))
            names.update(s["name"] for s in specs)
            for cpu in panel.cpus:
                data = study.read(key, cpu)
                hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
                runs = study.entry.checked(data, cpu, specs, frozen, panel)
                self.assertEqual(runs.keys(), {s["name"] for s in specs})
                self.assertEqual(len(data["rows"]), (4 + 2 * panel.native_each_side) * len(specs))
                launches += len(data["rows"])
                metered += sum(r["arm"] != "native" for r in data["rows"])
        self.assertEqual(len(hosts), 1)
        self.assertEqual((len(names), launches, metered), (2380, 25696, 19040))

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
