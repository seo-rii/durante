"""Keep the two new problems separate from the layout examples and earlier controls."""
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, trial_update_pairs as study
from collect import Invalid


class UpdatePairs(TestCase):
    def test_registered_readings_preserve_launch_order_and_client_identity(self):
        frozen = model.read_model()
        hosts = set()
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        for key in study.PANELS:
            specs, panel = study.cases(key), study.PANELS[key]
            for cpu in panel.cpus:
                data = study.read(key, cpu)
                hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
                runs = study.entry.checked(data, cpu, specs, frozen, panel)
                controls = 0 if key == "paired" else 8
                self.assertEqual(len(data["rows"]), (4 + controls) * len(specs))
                self.assertEqual(runs.keys(), {s["name"] for s in specs})
                self.assertTrue(all(len(arms.get("native", ())) == controls for arms in runs.values()))
        self.assertEqual(len(hosts), 1)
        with self.assertRaisesRegex(Invalid, "protocol"):
            study.entry.checked(study.read("motion", 0), 0, study.cases("address"), frozen, study.PANELS["address"])
        for bad in (True, 2, 3.0):
            with self.subTest(cpu=bad), self.assertRaises(Invalid):
                study.read("updates", bad)

    def test_frozen_inputs_and_client_roles(self):
        self.assertEqual(study.registrations(), dict(previous_cases=2306, cases=64, binaries=8, inputs=16))
        sizes = dict(paired=1964, branches=24, xornearest=24, changes=72, address=40, motion=40, updates=64)
        self.assertEqual(sizes.keys(), study.PANELS.keys())
        for key, panel in study.PANELS.items():
            with self.subTest(key=key):
                specs = study.cases(key)
                self.assertEqual(len(specs), sizes[key])
                self.assertEqual(model.fingerprint(specs), panel.registration)
                self.assertEqual(panel.clients, dict(base=study.earlier.CLIENTS["plus"],
                                                     plus=study.ADDRESS if key == "address" else study.MOTION))
                self.assertEqual(panel.cpus, (0, 2) if key in study.DEVELOPMENT else (1, 3))
                self.assertEqual(panel.native_each_side, 0 if key == "paired" else 4)

    def test_no_earlier_request_can_be_reused_as_a_new_input(self):
        rows = study.worker.packets("updates")
        rows[0] = study.worker.packets("keyslots")[0]
        with patch.object(study.worker, "packets", return_value=rows), self.assertRaisesRegex(Invalid, "cases"):
            study.cases("updates")
        with self.assertRaisesRegex(Invalid, "study"):
            study.cases("keyslots")

    def test_two_orders_cover_every_new_build_and_both_clients(self):
        panel = study.PANELS["updates"]
        specs = study.cases("updates")
        a, b = (list(study.entry.schedule(specs, cpu, panel)) for cpu in panel.cpus)
        for (item, first), (other, second) in zip(a, reversed(b), strict=True):
            self.assertEqual(item, other)
            self.assertEqual(first[4:8], (second[5], second[4], second[4], second[5]))
            for arms in (first, second):
                self.assertEqual(arms[:4] + arms[8:], ("native",) * 8)
                self.assertEqual(sorted(arms[4:8]), ["base", "base", "plus", "plus"])
