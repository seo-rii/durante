"""The new and original worker populations share one pair of clients and no inputs."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, revision, trial_entry as entry, trial_stride_history as study,
               trial_uniform_pairs as previous)
from collect import Invalid


class StrideHistory(TestCase):
    def test_same_inputs_and_orders_with_the_new_client_pair(self):
        plan = study.registrations()
        self.assertEqual(plan, dict(clients=study.recent.CLIENTS, cpus=(4, 6), schedules=previous.HISTORY,
                                    cases=2380, problems=78, binaries=312, launches=25_696))
        self.assertEqual(plan["clients"]["base"], previous.CLIENTS["plus"])
        self.assertNotIn(plan["clients"]["plus"], previous.CLIENTS.values())
        for key, panel in study.PANELS.items():
            original = previous.PANELS[key]
            self.assertEqual(panel, replace(original, clients=study.CLIENTS))
            for cpu in panel.cpus:
                self.assertEqual(list(entry.schedule(study.cases(key), cpu, panel)),
                                 list(entry.schedule(previous.cases(key), cpu, original)))

    def test_mixed_or_partial_recordings_cannot_register(self):
        panel = study.PANELS["paired"]
        for bad in (previous.PANELS["paired"], replace(panel, cpus=(6, 4)),
                    replace(panel, native_each_side=4), study.PANELS["branches"]):
            with patch.dict(study.PANELS, {"paired": bad}), self.assertRaises(Invalid):
                study.registrations()
        with patch.dict(study.PANELS, clear=True), self.assertRaises(Invalid):
            study.registrations()
        with self.assertRaises(Invalid):
            study.cases(study.recent.NEW)

    def test_all_historical_readings_and_controls_are_additional_launches(self):
        frozen = model.read_model()
        seen, hosts = set(), set()
        for source, total, metered in ((study.recent, 10_752, 3584), (study, 25_696, 19_040)):
            before, reports = len(seen), 0
            self.assertEqual(source.PANELS.keys(), source.PINS.keys())
            for key, panel in source.PANELS.items():
                self.assertEqual(set(panel.cpus), source.PINS[key].keys())
                specs = source.cases(key)
                for cpu in panel.cpus:
                    raw = source.read(key, cpu)
                    groups, rows = entry.checked_run(raw, cpu, specs, frozen, panel)
                    self.assertEqual(len(groups), len(specs))
                    self.assertEqual(len(rows), 4 * len(specs))
                    reports += len(rows)
                    seen.update(model.fingerprint(row) for row in raw["rows"])
                    hosts.add((raw["meta"]["machine"], raw["meta"]["kernel"]))
            self.assertEqual((len(seen) - before, reports), (total, metered))
        self.assertEqual((len(seen), len(hosts)), (36_448, 1))

    def test_wrong_schedule_cpu_or_previous_clients_cannot_substitute(self):
        raw = study.read("paired", 4)
        with patch.object(revision, "read", return_value=raw):
            for key, cpu in (("branches", 4), ("paired", 6), ("paired", 4.0), (study.recent.NEW, 4)):
                with self.assertRaises(Invalid):
                    study.read(key, cpu)
            with self.assertRaises(Invalid):
                previous.read("paired", 4)
            with self.assertRaises(Invalid):
                study.recent.read(study.recent.NEW, 4)
