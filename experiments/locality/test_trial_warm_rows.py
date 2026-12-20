"""Require the same input bytes, row history and two clocks on each warm-row replay."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_run, trial_warm_rows as study
from collect import Invalid


class WarmRows(TestCase):
    def test_input_sets_extend_the_prior_client_pair(self):
        previous = study.trial_table_loop
        self.assertEqual(study.CLIENTS["base"], previous.CLIENTS["plus"])
        self.assertEqual(study.CLIENTS["plus"], trial_run.BACKPORT_WARM_ROWS)
        self.assertNotIn(study.CLIENTS["plus"], previous.CLIENTS.values())
        self.assertEqual(study.PANELS.keys(), previous.PANELS.keys() | {"controls", "scales"})
        for key, panel in study.PANELS.items():
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            if key in previous.PANELS:
                self.assertEqual(replace(panel, clients=previous.CLIENTS), previous.PANELS[key])
        self.assertEqual(study.cases("controls"), study.row_origins.cases())
        scales = study.cases("scales")
        self.assertEqual(len(scales), 40)
        self.assertTrue({s["stdin"] for s in scales}.isdisjoint(s["stdin"] for s in study.cases("walk")))
        self.assertEqual({s["instructions"] for s in scales}, {study.feedback_walk.INSTRUCTIONS})
        for cpu in (0, True, 1.0):
            with self.assertRaises(Invalid):
                study.read("scales", cpu)
        with patch.dict(study.PINS["scales"], {1: study.PINS["walk"][1]}), self.assertRaises(Invalid):
            study.read("scales", 1)

    def test_independent_walks_preserve_both_readings(self):
        sizes = study.feedback_walk.SCALES
        self.assertEqual(len(sizes), 10)
        frozen = study.trial_feedback.model.read_model()
        for cpu in (1, 2):
            panel = study.PANELS["scales"]
            data = study.read("scales", cpu)
            with self.assertRaisesRegex(Invalid, "protocol"):
                study.entry.checked(data, cpu, study.cases("walk"), frozen, study.PANELS["walk"])
            for key in ("scales", "walk"):
                group = study.row_origins.checked(study.read(key, cpu), cpu, study.cases(key), frozen,
                                                  study.PANELS[key])
                for label, arms in group.items():
                    def charges(arm):
                        return [(r["activity"]["load_delay_x4"], r["worker_ns"]) for r in arms[arm]]

                    if "-independent-" in label or label.endswith("-hot"):
                        self.assertEqual(charges("base"), charges("plus"), label)
                    elif label.endswith(("-local", "-256KiB", "-1024KiB")):
                        for before, after in zip(charges("base"), charges("plus"), strict=True):
                            self.assertGreater(after[0], before[0], label)
                            self.assertGreater(after[1], before[1], label)

    def test_unfiltered_panels_keep_every_launch(self):
        report = study.score()
        self.assertEqual(report.keys(), study.PANELS.keys())
        self.assertEqual(sum(map(sum, report["paired"]["repeats"]["correct_counts"])), 14_014)
        self.assertEqual(len(report["scales"]["ratios"]), 20)
        for key, result in report.items():
            self.assertEqual(result["clients"], study.CLIENTS)
            self.assertEqual(result["registration"], study.PANELS[key].registration)
            self.assertFalse(result["trusted_verdict_eligible"])
            if key == "paired":
                self.assertEqual(result["launches"], 15_712)
            else:
                self.assertEqual(result["launches"], 24 * len(study.cases(key)))
                self.assertEqual(set(result["cases"]), {s["name"] for s in study.cases(key)})
