"""The direct baseline must change only the comparison client."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, trial_guard_baseline as study, trial_guard_pairs as previous
from collect import Invalid


class InstalledSchedule(TestCase):
    def test_replay_every_schedule_on_the_same_two_cpus(self):
        plan = study.registrations()
        clients = dict(base=model.R1_CLIENT, plus=previous.pilots.GUARD)
        self.assertEqual(plan, dict(previous.registrations(), clients=clients))
        self.assertEqual(plan["cpus"], (4, 6))
        self.assertEqual(plan["history"]["cases"] + plan["ready"]["cases"], 2956)
        self.assertEqual(plan["history"]["launches"] + plan["ready"]["launches"], 39_520)
        for key, panel in previous.PANELS.items():
            self.assertEqual(study.PANELS[key], replace(panel, clients=clients))
            self.assertEqual(study.cases(key), previous.cases(key))

    def test_reject_other_client_or_different_controls(self):
        for field, wrong in (("base", previous.CLIENTS["base"]), ("plus", model.R1_CLIENT)):
            with self.subTest(field=field), patch.dict(study.CLIENTS, {field: wrong}), self.assertRaises(Invalid):
                study.registrations()
        for key in ("paired", "reuse", study.NEW):
            panel = study.PANELS[key]
            for changed in (dict(cpus=(6, 4)), dict(native_each_side=1), dict(clients=previous.CLIENTS)):
                with self.subTest(key=key, field=changed), patch.dict(study.PANELS, {key: replace(panel, **changed)}):
                    with self.assertRaises(Invalid):
                        study.registrations()
        with self.assertRaises(Invalid):
            study.cases("other")
        with self.assertRaises(Invalid):
            study.read("other", 4)
