"""Check guarded reads on the previous workload and a separate pair of problems."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, revision, trial_checked_pairs, trial_entry as entry, trial_reload_pairs
from collect import Invalid


class CheckedSchedules(TestCase):
    study = trial_checked_pairs
    groups = ("owner-span", "ids-steps")
    recorded = groups

    def test_preserve_the_previous_schedule_and_keep_new_inputs_separate(self):
        study = self.study
        old, new = study.DEVELOPMENT, study.NEW
        self.assertEqual((old, new), self.groups)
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
        study = self.study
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
        study = self.study
        self.assertEqual(study.PINS.keys(), set(self.recorded))
        frozen = model.read_model()
        for key in self.recorded:
            panel = study.PANELS[key]
            self.assertEqual(study.PINS[key].keys(), {4, 6})
            for cpu in (4, 6):
                data = study.read(key, cpu)
                groups, metered = entry.checked_run(data, cpu, study.cases(key), frozen, panel)
                self.assertEqual((len(groups), len(metered), len(data["rows"])), (64, 256, 768))
            other = study.read(key, 6)
            with patch.object(revision, "read", return_value=other), self.assertRaisesRegex(Invalid, "archive"):
                study.read(key, 4)
            previous_panel = study.previous.PANELS[study.DEVELOPMENT]
            swapped = study.previous.read(study.DEVELOPMENT, previous_panel.cpus[0])
            with patch.object(revision, "read", return_value=swapped), self.assertRaisesRegex(Invalid, "archive"):
                study.read(key, 4)
        if study.NEW in self.recorded:
            previous = study.read(study.DEVELOPMENT, 4)
            with patch.object(revision, "read", return_value=previous), self.assertRaisesRegex(Invalid, "archive"):
                study.read(study.NEW, 4)

    def test_reject_other_panels_and_cpus(self):
        study = self.study
        with self.assertRaises(Invalid):
            study.cases("routing-sum")
        old = study.DEVELOPMENT
        for key, cpu in (("links-grid", 4), (old, 0), (old, 4.0), (old, False)):
            with self.assertRaises(Invalid):
                study.read(key, cpu)


class ReloadSchedules(CheckedSchedules):
    study = trial_reload_pairs
    groups = ("ids-steps", "join-pairs")
    recorded = ("ids-steps",)

    def test_unrecorded_group_is_closed(self):
        with self.assertRaises(Invalid):
            self.study.read(self.study.NEW, 4)
