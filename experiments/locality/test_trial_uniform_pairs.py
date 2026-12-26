"""The library and clock are independent of both the server and the problem."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, revision, trial_entry as entry, trial_uniform_pairs as study
from collect import Invalid


class CommonClients(TestCase):
    def test_complete_disjoint_schedules_and_opposite_orders(self):
        plan = study.registrations()
        self.assertEqual(plan["clients"], dict(base=model.R1_CLIENT, plus=study.recent.CLIENTS["plus"]))
        self.assertEqual(plan["history"], dict(cases=2380, problems=78, binaries=312, launches=25_696))
        self.assertEqual(plan["ready"], dict(cases=384, problems=12, binaries=48, launches=9_216))
        self.assertEqual((len(study.HISTORY), len(study.READY)), (9, 6))
        self.assertEqual(plan["cpus"], (4, 6))
        for key, panel in study.PANELS.items():
            specs = study.cases(key)
            self.assertEqual(panel.clients, plan["clients"])
            self.assertEqual(panel.cpus, plan["cpus"])
            self.assertEqual(panel.native_each_side, 0 if key == "paired" else 4)
            left, right = (list(entry.schedule(specs, cpu, panel)) for cpu in panel.cpus)
            self.assertEqual(len(left), len(specs))
            controls = ("native",) * panel.native_each_side
            for i, ((a, before), (b, after)) in enumerate(zip(left, reversed(right), strict=True)):
                self.assertEqual(a, b)
                x, y = ("base", "plus") if i % 2 == 0 else ("plus", "base")
                self.assertEqual(before, (*controls, x, y, y, x, *controls))
                self.assertEqual(after, (*controls, y, x, x, y, *controls))

    def test_reject_missing_swapped_or_locally_substituted_clients(self):
        key = "paired"
        panel = study.PANELS[key]
        for wrong in (replace(panel, clients=study.recent.CLIENTS), replace(panel, cpus=(6, 4)),
                      replace(panel, native_each_side=4), study.PANELS["price-flow"]):
            with patch.dict(study.PANELS, {key: wrong}), self.assertRaises(Invalid):
                study.registrations()
        with patch.dict(study.PANELS, clear=True), self.assertRaises(Invalid):
            study.registrations()
        with self.assertRaises(Invalid):
            study.cases("unregistered")

    def test_all_paired_recordings_keep_every_input_and_both_cpu_orders(self):
        frozen = model.read_model()
        self.assertEqual(study.PANELS.keys(), study.PINS.keys())
        seen, hosts = set(), set()
        for schedules, size, count in ((study.HISTORY, 2380, 25_696), (study.READY, 384, 9_216)):
            previous = len(seen)
            metered = 0
            for key in schedules:
                panel = study.PANELS[key]
                specs = study.cases(key)
                self.assertEqual(set(study.PINS[key]), set(panel.cpus))
                for cpu in panel.cpus:
                    raw = study.read(key, cpu)
                    groups, rows = entry.checked_run(raw, cpu, specs, frozen, panel)
                    self.assertEqual(len(groups), len(specs))
                    metered += len(rows)
                    seen.update(model.fingerprint(row) for row in raw["rows"])
                    hosts.add((raw["meta"]["machine"], raw["meta"]["kernel"]))
            self.assertEqual((len(seen) - previous, metered), (count, 8 * size))
        self.assertEqual((len(seen), len(hosts)), (34_912, 1))

    def test_client_and_cpu_substitutions_fail_before_scoring(self):
        original = study.read("price-flow", 4)
        with patch.object(revision, "read", return_value=original):
            for key, cpu in (("paired", 4), ("price-flow", 6), ("price-flow", 4.0), ("unregistered", 4)):
                with self.assertRaises(Invalid):
                    study.read(key, cpu)
            with self.assertRaises(Invalid):
                study.recent.read("price-flow", 4)
