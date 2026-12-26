"""Check the two new problems and all ten previous problems under one client pair."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, revision, trial_entry as entry, trial_ready_clients as earlier,
               trial_terminal_pairs as study)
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

    def test_all_launches_use_the_registered_pair_and_distinct_captures(self):
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        frozen = model.read_model()
        seen, hosts = set(), set()
        for key, panel in study.PANELS.items():
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            for cpu in panel.cpus:
                data = study.read(key, cpu)
                groups, reports = entry.checked_run(data, cpu, study.cases(key), frozen, panel)
                self.assertEqual((len(groups), len(reports), len(data["rows"])), (64, 256, 768))
                seen.update(model.fingerprint(row) for row in data["rows"])
                hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
        self.assertEqual((len(seen), len(hosts)), (9_216, 1))
        fresh = study.read(study.NEW, 4)
        with patch.object(revision, "read", return_value=fresh):
            for key, cpu in ((study.NEW, 6), (study.NEW, 4.0), ("join-pairs", 4), ("reuse", 4)):
                with self.assertRaises(Invalid):
                    study.read(key, cpu)
            with self.assertRaises(Invalid):
                earlier.read("join-pairs", 4)
