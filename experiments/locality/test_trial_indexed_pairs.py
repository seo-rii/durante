"""Keep the two development schedules separate from the two new problems."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, revision, trial_entry as entry, trial_indexed_pairs as study
from collect import Invalid


class IndexedSchedules(TestCase):
    def test_only_the_client_pair_and_cpu_order_change_on_development(self):
        old = study.previous
        self.assertEqual(study.CLIENTS["base"], old.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], old.CLIENTS.values())
        self.assertEqual(study.DEVELOPMENT, ("links-grid", "routing-sum"))
        self.assertEqual(study.NEW, "owner-span")
        self.assertEqual(study.PANELS.keys(), {*study.DEVELOPMENT, study.NEW})
        for key in study.DEVELOPMENT:
            self.assertEqual(study.PANELS[key], replace(old.PANELS[key], clients=study.CLIENTS, cpus=(0, 2)))
            self.assertEqual(study.cases(key), old.cases(key))
        self.assertEqual(study.PANELS[study.NEW].prepare.keywords["batch"], study.fresh.BATCH)
        with self.assertRaises(Invalid):
            study.cases("reuse")

    def test_same_controls_and_reversed_order_for_all_three_panels(self):
        names = set()
        native = ("native",) * 4
        for key, panel in study.PANELS.items():
            cases = study.cases(key)
            self.assertEqual(panel.clients, study.CLIENTS)
            self.assertEqual((panel.cpus, panel.native_each_side), ((0, 2), 4))
            self.assertEqual(model.fingerprint(cases), panel.registration)
            left, right = [list(entry.schedule(cases, cpu, panel)) for cpu in panel.cpus]
            self.assertEqual(len(left), 64)
            for (spec, first), (other, second) in zip(left, reversed(right), strict=True):
                self.assertEqual(spec, other)
                self.assertNotIn(spec["name"], names)
                names.add(spec["name"])
                a, b = first[4:6]
                self.assertEqual({a, b}, set(study.CLIENTS))
                self.assertEqual(first, (*native, a, b, b, a, *native))
                self.assertEqual(second, (*native, b, a, a, b, *native))
        self.assertEqual(len(names), 192)

    def test_pin_each_client_schedule_and_metered_result(self):
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        frozen = model.read_model()
        for key, panel in study.PANELS.items():
            for cpu in panel.cpus:
                data = study.read(key, cpu)
                rows, ordered = entry.checked_run(data, cpu, study.cases(key), frozen, panel)
                self.assertEqual((len(rows), len(ordered)), (64, 256))
                self.assertEqual(len(data["rows"]), 768)
        for key, cpu in (("reuse", 0), ("owner-span", 1), ("links-grid", False), ("routing-sum", 2.0)):
            with self.assertRaises(Invalid):
                study.read(key, cpu)
        second = study.read("owner-span", 2)
        with patch.object(revision, "read", return_value=second):
            for key, cpu in (("owner-span", 0), ("routing-sum", 2)):
                with self.assertRaisesRegex(Invalid, "archive"):
                    study.read(key, cpu)
