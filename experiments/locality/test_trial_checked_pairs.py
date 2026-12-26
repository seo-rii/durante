"""Check guarded reads on the previous workload and a separate pair of problems."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, revision, trial_checked_pairs as study, trial_entry as entry
from collect import Invalid


class CheckedSchedules(TestCase):
    def test_preserve_the_indexed_schedule_and_keep_new_inputs_separate(self):
        old, new = study.DEVELOPMENT, study.NEW
        self.assertEqual((old, new), ("owner-span", "ids-steps"))
        self.assertEqual(study.PANELS.keys(), {old, new})
        self.assertEqual(study.CLIENTS["base"], study.previous.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], study.previous.CLIENTS.values())
        expected = replace(study.previous.PANELS[old], clients=study.CLIENTS, cpus=(4, 6))
        self.assertEqual(study.PANELS[old], expected)
        self.assertEqual(study.PANELS[new].prepare.keywords["batch"], study.fresh.BATCH)
        prior, fresh = study.cases(old), study.cases(new)
        self.assertEqual(prior, study.previous.cases(old))
        self.assertEqual(fresh, study.fresh.cases())
        for field in ("name", "binary", "stdin"):
            self.assertTrue({s[field] for s in prior}.isdisjoint(s[field] for s in fresh), field)

    def test_opposite_orders_bracketed_by_four_native_runs_on_each_side(self):
        native = ("native",) * 4
        for key, panel in study.PANELS.items():
            self.assertEqual((panel.clients, panel.cpus, panel.native_each_side), (study.CLIENTS, (4, 6), 4))
            cases = study.cases(key)
            self.assertEqual(model.fingerprint(cases), panel.registration)
            self.assertEqual(len({s["name"] for s in cases}), 64)
            first, second = [list(entry.schedule(cases, cpu, panel)) for cpu in panel.cpus]
            self.assertEqual(len(first), 64)
            for i, ((spec, left), (other, right)) in enumerate(zip(first, reversed(second), strict=True)):
                self.assertEqual(spec, other)
                a, b = ("base", "plus") if i % 2 == 0 else ("plus", "base")
                self.assertEqual(left, (*native, a, b, b, a, *native))
                self.assertEqual(right, (*native, b, a, a, b, *native))

    def test_recordings_are_pinned_to_their_inputs_and_cpu(self):
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        frozen = model.read_model()
        for key, panel in study.PANELS.items():
            self.assertEqual(study.PINS[key].keys(), {4, 6})
            for cpu in (4, 6):
                data = study.read(key, cpu)
                groups, metered = entry.checked_run(data, cpu, study.cases(key), frozen, panel)
                self.assertEqual((len(groups), len(metered), len(data["rows"])), (64, 256, 768))
            other = study.read(key, 6)
            with patch.object(revision, "read", return_value=other), self.assertRaisesRegex(Invalid, "archive"):
                study.read(key, 4)
        previous = study.read(study.DEVELOPMENT, 4)
        with patch.object(revision, "read", return_value=previous), self.assertRaisesRegex(Invalid, "archive"):
            study.read(study.NEW, 4)

    def test_reject_other_panels_and_cpus(self):
        with self.assertRaises(Invalid):
            study.cases("routing-sum")
        for key, cpu in (("links-grid", 4), ("owner-span", 0), ("owner-span", 4.0), ("owner-span", False)):
            with self.assertRaises(Invalid):
                study.read(key, cpu)
