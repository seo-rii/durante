"""Verify the two compiled record layouts without relaxing the existing controls."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_record_walk as study
from collect import Invalid


class RecordWalk(TestCase):
    def test_only_client_builds_change(self):
        prior = study.feedback
        self.assertEqual(study.CLIENTS["base"], prior.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], prior.CLIENTS.values())
        self.assertEqual(study.PANELS.keys() - prior.PANELS.keys(), {"transducer"})
        for key, panel in study.PANELS.items():
            if key in prior.PANELS:
                self.assertEqual(replace(panel, clients=prior.CLIENTS), prior.PANELS[key])
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            for cpu in (False, 1.0, -1):
                with self.assertRaises(Invalid):
                    study.read(key, cpu)
        with patch.dict(study.PINS["roads"], {1: prior.PINS["roads"][1]}), self.assertRaises(Invalid):
            study.read("roads", 1)
        with self.assertRaisesRegex(Invalid, "protocol"):
            study.entry.checked(prior.read("roads", 1), 1, prior.cases("roads"),
                                prior.model.read_model(), study.PANELS["roads"])

    def test_single_load_controls_are_unchanged(self):
        result = study.feedback.comparison("walk", panels=study.PANELS, reader=study.read)
        self.assertEqual(len(result["cases"]), 12)
        for name, runs in result["cases"].items():
            for cpu, values in runs.items():
                self.assertEqual(values["base"], values["plus"], (name, cpu))

    def test_both_compilers_recover_dispersed_routes(self):
        result = study.feedback.comparison("roads", panels=study.PANELS, reader=study.read)
        for build in study.feedback.waypoints.BUILDS:
            local, wide = study.feedback.pairs("roads")[f"{build}/1048576"]
            for cpu in study.PANELS["roads"].cpus:
                narrow = result["cases"][local][cpu]
                broad = result["cases"][wide][cpu]
                self.assertGreater(min(broad["plus"]["delay"]), max(broad["base"]["delay"]))
                self.assertGreater(min(broad["plus"]["delay"]), max(narrow["plus"]["delay"]))

    def test_new_layouts_have_disjoint_executables(self):
        extra = study.cases("transducer")
        self.assertEqual({s["name"] for s in extra}, {"transducer/" + name for name in study.transducer.labels()})
        self.assertEqual(len({s["binary"] for s in extra}), 4)
        previous = {b["binary"] for k in study.feedback.PANELS for b in study.cases(k)}
        self.assertTrue(previous.isdisjoint(s["binary"] for s in extra))
        for n, order in study.transducer.SAMPLES:
            cases = [s for s in extra if s["name"].endswith(f"/{n}/{order}")]
            self.assertEqual(len(cases), 4)
            self.assertEqual(len({(s["stdin"], s["stdout"]) for s in cases}), 1)
        with self.assertRaisesRegex(Invalid, "protocol"):
            study.entry.checked(study.read("transducer", 1), 1, extra,
                                study.feedback.model.read_model(), study.PANELS["transfer"])

    def test_replay_checks_every_launch(self):
        report = study.score()
        self.assertEqual(report.keys(), study.PANELS.keys())
        for key, n in dict(paired=15_712, walk=288, transfer=576, roads=288, transducer=576).items():
            self.assertEqual(report[key]["launches"], n)
            self.assertFalse(report[key]["trusted_verdict_eligible"])
            self.assertEqual(report[key]["clients"], study.CLIENTS)
            self.assertEqual(report[key]["registration"], study.PANELS[key].registration)
        self.assertEqual(sum(map(sum, report["paired"]["repeats"]["correct_counts"])), 14_014)
        self.assertEqual({len(report[k]["cases"]) for k in ("walk", "roads")}, {12})
        self.assertEqual(len(report["transfer"]["cases"]), 24)
        self.assertEqual(len(report["transducer"]["cases"]), 24)
        self.assertEqual(len(report["transducer"]["ratios"]), 12)
