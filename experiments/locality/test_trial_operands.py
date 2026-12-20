"""Keep the new arithmetic comparison independent of the first motion recordings."""
from unittest import TestCase

from . import default_model as model, trial_operands as study
from collect import Invalid


class OperandSchedule(TestCase):
    def test_both_captures_use_the_registered_clients_and_all_repeats(self):
        hosts = set()
        frozen = model.read_model()
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        for key in study.PANELS:
            specs = study.cases(key)
            panel = study.PANELS[key]
            for cpu in panel.cpus:
                data = study.read(key, cpu)
                hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
                runs = study.entry.checked(data, cpu, specs, frozen, panel)
                self.assertEqual(len(data["rows"]), (4 + 2 * panel.native_each_side) * len(specs))
                self.assertEqual(runs.keys(), {s["name"] for s in specs})
        self.assertEqual(len(hosts), 1)
        for wrong in (True, 0, 3.0):
            with self.subTest(cpu=wrong), self.assertRaises(Invalid):
                study.read("operands", wrong)

    def test_all_registered_inputs_and_controls_are_fixed(self):
        self.assertEqual(study.registrations(), dict(previous_cases=2370, cases=64, binaries=8, inputs=16))
        counts = dict(paired=1964, branches=24, xornearest=24, changes=72, keyslots=40, updates=64, operands=64)
        self.assertEqual(study.PANELS.keys(), counts.keys())
        self.assertEqual(study.CLIENTS["base"], study.previous.MOTION)
        self.assertNotEqual(study.CLIENTS["base"], study.CLIENTS["plus"])
        for key, panel in study.PANELS.items():
            with self.subTest(key=key):
                specs = study.cases(key)
                self.assertEqual(len(specs), counts[key])
                self.assertEqual(model.fingerprint(specs), panel.registration)
                self.assertEqual(panel.clients, study.CLIENTS)
                self.assertEqual(panel.cpus, (1, 3))
                self.assertEqual(panel.native_each_side, 0 if key == "paired" else 4)
        for wrong in ("address", "motion", "prospective"):
            with self.subTest(key=wrong), self.assertRaises(Invalid):
                study.cases(wrong)
