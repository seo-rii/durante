"""Check that table dependencies are separated from addressing and native timing."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_feedback as study
from collect import Invalid


class FeedbackInputs(TestCase):
    def test_registrations_and_clients_do_not_mix(self):
        prior = study.trial_cadence
        self.assertEqual(study.CLIENTS["base"], prior.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], prior.CLIENTS.values())
        for key, panel in study.PANELS.items():
            self.assertEqual(panel.clients, study.CLIENTS)
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            if key in prior.PANELS:
                self.assertEqual(replace(panel, clients=prior.CLIENTS), prior.PANELS[key])
            for cpu in (float(panel.cpus[0]), True, -1):
                with self.assertRaises(Invalid):
                    study.read(key, cpu)
        with patch.dict(study.PINS["roads"], {1: study.PINS["walk"][1]}), self.assertRaises(Invalid):
            study.read("roads", 1)
        for fn in (study.pairs, study.cases):
            with self.assertRaises(Invalid):
                fn("missing")
        with self.assertRaises(Invalid):
            study.read("other", 0)

    def test_same_number_of_trials_cannot_substitute_for_one_another(self):
        f = study.model.read_model()
        for key, other in (("roads", "walk"), ("walk", "roads")):
            data, cases = study.read(key, 1), study.cases(key)
            self.assertEqual(len(cases), 12)
            with self.assertRaisesRegex(Invalid, "protocol"):
                study.entry.checked(data, 1, cases, f, study.PANELS[other])
            with self.assertRaisesRegex(Invalid, "schedule"):
                study.entry.checked(data, 1, study.cases(other), f, study.PANELS[key])
        data = study.read("walk", 1)
        data["rows"][4]["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(Invalid, "non-delay"):
            study.row_origins.checked(data, 1, study.cases("walk"), f, study.PANELS["walk"])

    def test_comparisons_preserve_program_and_direction(self):
        for key in ("walk", "roads"):
            specs = {s["name"]: s for s in study.cases(key)}
            pairs = study.pairs(key)
            self.assertEqual(len(pairs), 6)
            self.assertEqual({x for p in pairs.values() for x in p}, specs.keys())
            for label, (a, b) in pairs.items():
                self.assertEqual(specs[a]["binary"], specs[b]["binary"])
                self.assertNotEqual(specs[a]["stdin"], specs[b]["stdin"])
                if key == "walk":
                    self.assertEqual((label, b), (a.removeprefix("walk/").replace("-independent-", "/"),
                                                  a.replace("-independent-", "-loaded-")))
                    self.assertEqual(specs[a]["stdout"], specs[b]["stdout"])
                    self.assertEqual(specs[a]["instructions"], specs[b]["instructions"])
                else:
                    self.assertEqual((a, b), (f"waypoints/{label}/local", f"waypoints/{label}/wide"))

    def test_identical_addresses_require_the_loaded_index(self):
        report = study.comparison("walk")
        for label, case in report["cases"].items():
            for cpu, row in case.items():
                before, after = [row[k]["delay"] for k in ("base", "plus")]
                if label.endswith("-loaded-dispersed"):
                    self.assertGreater(min(after), max(before), (label, cpu))
                else:
                    self.assertEqual(after, before, (label, cpu))

    def test_all_programs_and_repeats_are_diagnostic_only(self):
        report = study.score()
        self.assertEqual(report.keys(), study.PANELS.keys())
        for key, count in dict(paired=15_712, walk=288, transfer=576, roads=288).items():
            self.assertEqual(report[key]["launches"], count)
            self.assertEqual(report[key]["clients"], study.CLIENTS)
            self.assertEqual(report[key]["registration"], study.PANELS[key].registration)
            self.assertFalse(report[key]["trusted_verdict_eligible"])
            if key != "paired":
                for arm in study.CLIENTS:
                    self.assertEqual(report[key]["absolute"][arm]["n"], count // 24)
                    self.assertEqual(report[key]["relative"][arm]["n"], count // 24)
        self.assertEqual(sum(map(sum, report["paired"]["repeats"]["correct_counts"])), 14_014)
