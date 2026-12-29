"""The new and original worker populations share one pair of clients and no inputs."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_entry as entry, trial_stride_history as study, trial_uniform_pairs as previous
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
