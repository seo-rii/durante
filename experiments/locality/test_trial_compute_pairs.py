"""Hold the client, binaries and measurement schedules fixed across the comparison."""
from dataclasses import replace
from unittest import TestCase

from . import default_model as model, trial_compute_pairs as study
from collect import Invalid


class ComputeSchedule(TestCase):
    def test_both_orders_of_every_direct_run(self):
        hosts = set()
        frozen = model.read_model()
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        for key, panel in study.PANELS.items():
            specs = study.cases(key)
            for cpu in panel.cpus:
                data = study.read(key, cpu)
                hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
                runs = study.entry.checked(data, cpu, specs, frozen, panel)
                self.assertEqual(len(data["rows"]), (4 + 2 * panel.native_each_side) * len(specs))
                self.assertEqual(runs.keys(), {s["name"] for s in specs})
        self.assertEqual(len(hosts), 1)
        for wrong in (True, 2, 3.0):
            with self.subTest(cpu=wrong), self.assertRaises(Invalid):
                study.read("compute", wrong)

    def test_registered_programs_and_controls(self):
        self.assertEqual(study.registrations(), dict(previous_cases=2434, cases=64, binaries=8, inputs=16))
        self.assertEqual(study.PANELS.keys(), {*study.previous.PANELS, "compute"})
        self.assertEqual(study.CLIENTS["base"], study.previous.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], study.previous.CLIENTS.values())
        for key, panel in study.PANELS.items():
            with self.subTest(key=key):
                self.assertEqual(panel.clients, study.CLIENTS)
                self.assertEqual(panel.cpus, (1, 3))
                self.assertEqual(model.fingerprint(study.cases(key)), panel.registration)
                if key == "compute":
                    self.assertEqual(panel.native_each_side, 4)
                    self.assertEqual({s["name"].split("/")[0] for s in study.cases(key)}, {"ballots", "rectsum"})
                else:
                    self.assertEqual(panel, replace(study.previous.PANELS[key], clients=study.CLIENTS))
        for bad in ("compute-native", "motion", "address"):
            with self.subTest(key=bad), self.assertRaises(Invalid):
                study.cases(bad)
