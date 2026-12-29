"""Keep both clients and the new control fixed before opening measurements."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_guard_pairs as study, trial_remap_pairs as previous
from collect import Invalid


class GuardComparison(TestCase):
    def test_one_pair_for_both_workers_and_one_fresh_schedule(self):
        plan = study.registrations()
        self.assertEqual(plan["clients"], dict(base=study.pilots.REMAP, plus=study.pilots.GUARD))
        self.assertEqual(plan["cpus"], (4, 6))
        self.assertEqual(plan["history"], dict(cases=2380, problems=78, binaries=312, launches=25_696))
        self.assertEqual(plan["ready"], dict(cases=576, problems=18, binaries=72, launches=13_824))
        self.assertEqual(plan["schedules"], (*previous.PANELS, "stamp-queue"))
        self.assertEqual(study.DEVELOPMENT, previous.READY)
        self.assertEqual(study.fresh.registrations(),
                         dict(previous_cases=3074, cases=64, binaries=8, inputs=16))
        for key, old in previous.PANELS.items():
            self.assertEqual(study.PANELS[key], replace(old, clients=study.CLIENTS))
            self.assertEqual(study.cases(key), previous.cases(key))

    def test_new_programs_keep_two_arms_in_each_order_between_native_controls(self):
        panel = study.PANELS[study.NEW]
        specs = study.cases(study.NEW)
        self.assertEqual({s["name"].split("/")[0] for s in specs}, {"stampmap", "queuepeak"})
        left, right = (list(study.entry.schedule(specs, cpu, panel)) for cpu in (4, 6))
        native = ("native",) * 4
        for i, ((a, first), (b, second)) in enumerate(zip(left, reversed(right), strict=True)):
            self.assertEqual(a, b)
            x, y = ("plus", "base") if i % 2 else ("base", "plus")
            self.assertEqual(first, (*native, x, y, y, x, *native))
            self.assertEqual(second, (*native, y, x, x, y, *native))

    def test_substitutions_fail_before_capture(self):
        with patch.dict(study.CLIENTS, base=study.pilots.SPILL), self.assertRaises(Invalid):
            study.registrations()
        for name in ("paired", previous.NEW, study.NEW):
            panel = study.PANELS[name]
            for bad in (replace(panel, cpus=(6, 4)), replace(panel, clients=previous.CLIENTS),
                        replace(panel, native_each_side=1), replace(panel, registration="0" * 64)):
                with self.subTest(name=name), patch.dict(study.PANELS, {name: bad}), self.assertRaises(Invalid):
                    study.registrations()
        with self.assertRaises(Invalid):
            study.cases("other")
