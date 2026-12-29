"""Keep the same pair, schedule and clock before and after opening the new worker runs."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_entry as entry, trial_remap_pairs as study
from collect import Invalid


class AccessComparison(TestCase):
    def test_replay_all_old_cases_then_one_new_pair(self):
        plan = study.registrations()
        self.assertEqual(plan["clients"], dict(base=study.previous.CLIENTS["plus"], plus=study.pilots.REMAP))
        self.assertEqual(plan["cpus"], (4, 6))
        self.assertEqual(plan["history"], dict(cases=2380, problems=78, binaries=312, launches=25_696))
        self.assertEqual(plan["ready"], dict(cases=512, problems=16, binaries=64, launches=12_288))
        self.assertEqual(plan["schedules"], (*study.HISTORY, *study.DEVELOPMENT, "badge-aisle"))
        self.assertEqual((len(study.HISTORY), len(study.DEVELOPMENT)), (9, 7))
        for key, panel in study.PANELS.items():
            with self.subTest(key=key):
                self.assertEqual(panel.clients, plan["clients"])
                self.assertEqual(panel.cpus, plan["cpus"])
                self.assertEqual(panel.native_each_side, 0 if key == "paired" else 4)
                specs = study.cases(key)
                left, right = (list(entry.schedule(specs, cpu, panel)) for cpu in panel.cpus)
                self.assertEqual(len(left), len(specs))
                native = ("native",) * panel.native_each_side
                for i, ((a, before), (b, after)) in enumerate(zip(left, reversed(right), strict=True)):
                    self.assertEqual(a, b)
                    x, y = ("base", "plus") if i % 2 == 0 else ("plus", "base")
                    self.assertEqual(before, (*native, x, y, y, x, *native))
                    self.assertEqual(after, (*native, y, x, x, y, *native))

    def test_reject_crossovers_and_local_schedule_changes(self):
        for key in ("paired", "depot-zone", study.NEW):
            panel = study.PANELS[key]
            for wrong in (replace(panel, clients=study.previous.CLIENTS), replace(panel, cpus=(6, 4)),
                          replace(panel, native_each_side=1), replace(panel, registration="0" * 64)):
                with self.subTest(key=key), patch.dict(study.PANELS, {key: wrong}), self.assertRaises(Invalid):
                    study.registrations()
        with patch.dict(study.CLIENTS, plus=study.pilots.SPILL), self.assertRaises(Invalid):
            study.registrations()
        with patch.dict(study.PANELS, clear=True), self.assertRaises(Invalid):
            study.registrations()
        with self.assertRaises(Invalid):
            study.cases("other")
