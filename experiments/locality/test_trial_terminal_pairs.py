"""Check the two new problems and all ten previous problems under one client pair."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_entry as entry, trial_ready_clients as earlier, trial_terminal_pairs as study
from collect import Invalid


class TerminalAccess(TestCase):
    def test_new_group_cannot_replace_an_earlier_problem_or_client(self):
        report = study.registrations()
        self.assertEqual((report["problems"], report["cases"]), (12, 384))
        self.assertEqual(study.DEVELOPMENT, tuple(earlier.PANELS))
        self.assertEqual(study.NEW, "price-flow")
        self.assertEqual(study.CLIENTS["base"], earlier.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], earlier.CLIENTS.values())
        self.assertEqual(report["groups"], {**earlier.registrations()["groups"],
                         study.NEW: dict(previous_cases=320, cases=64, binaries=8, inputs=16)})
        for key, panel in study.PANELS.items():
            self.assertEqual(panel.prepare.keywords, {"batch": study.REGISTRATIONS[key].BATCH})
            self.assertEqual(panel.clients, study.CLIENTS)
            left, right = (list(entry.schedule(study.cases(key), cpu, panel)) for cpu in panel.cpus)
            self.assertEqual(len(left), 64)
            native = ("native",) * 4
            for i, ((a, before), (b, after)) in enumerate(zip(left, reversed(right), strict=True)):
                self.assertEqual(a, b)
                x, y = ("base", "plus") if i % 2 == 0 else ("plus", "base")
                self.assertEqual(before, (*native, x, y, y, x, *native))
                self.assertEqual(after, (*native, y, x, x, y, *native))

    def test_reject_mismatched_panels(self):
        panel = study.PANELS[study.NEW]
        for invalid in (earlier.PANELS["join-pairs"], replace(panel, clients=earlier.CLIENTS),
                        replace(panel, cpus=(0, 2)), replace(panel, native_each_side=3),
                        replace(panel, registration=earlier.PANELS["join-pairs"].registration)):
            with patch.dict(study.PANELS, {study.NEW: invalid}), self.assertRaises(Invalid):
                study.registrations()
        with self.assertRaises(Invalid):
            study.cases("reuse")
