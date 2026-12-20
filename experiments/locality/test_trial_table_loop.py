"""Check direct table feedback against the previous two-field sampler."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_table_loop as study
from collect import Invalid


class TableFeedback(TestCase):
    def test_panels_and_prior_builds_are_bound(self):
        previous = study.trial_record_walk
        self.assertEqual(study.CLIENTS["base"], previous.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], previous.CLIENTS.values())
        self.assertEqual(study.PANELS.keys(), previous.PANELS.keys())
        for key, panel in study.PANELS.items():
            self.assertEqual(replace(panel, clients=previous.CLIENTS), previous.PANELS[key])
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
        for cpu in (0, 1.0, True):
            with self.assertRaises(Invalid):
                study.read("transducer", cpu)
        with patch.dict(study.PINS["roads"], {1: previous.PINS["roads"][1]}), self.assertRaises(Invalid):
            study.read("roads", 1)

    def test_recovered_loads_in_both_layouts_and_both_compilers(self):
        old = study.trial_record_walk
        for cpu in (1, 2):
            panel = study.PANELS["transducer"]
            cases = study.cases("transducer")
            frozen = study.trial_feedback.model.read_model()
            with self.assertRaisesRegex(Invalid, "protocol"):
                study.entry.checked(old.read("transducer", cpu), cpu, cases, frozen, panel)
            data = study.read("transducer", cpu)
            groups = study.entry.checked(data, cpu, cases, frozen, panel)
            for build in old.transducer.BUILDS:
                label = f"transducer/{build}/524288"
                global_group, local_group = groups[label + "/global"], groups[label + "/local"]

                def delays(group, arm):
                    return [r["activity"]["load_delay_x4"] for r in group[arm]]

                self.assertGreater(min(delays(global_group, "plus")), max(delays(global_group, "base")))
                self.assertGreater(min(delays(global_group, "plus")), max(delays(local_group, "plus")))

    def test_replay_includes_timing_and_slowdown_comparisons(self):
        report = study.score()
        self.assertEqual(report.keys(), study.PANELS.keys())
        for key, n in dict(paired=15_712, walk=288, transfer=576, roads=288, transducer=576).items():
            self.assertEqual(report[key]["launches"], n)
            self.assertEqual(report[key]["clients"], study.CLIENTS)
            self.assertFalse(report[key]["trusted_verdict_eligible"])
            self.assertEqual(report[key]["registration"], study.PANELS[key].registration)
            if key != "paired":
                self.assertEqual(len(report[key]["cases"]), n // 24)
                self.assertEqual(len(report[key]["ratios"]), n // 48)
        self.assertEqual(sum(map(sum, report["paired"]["repeats"]["correct_counts"])), 14_014)
        for case in report["walk"]["cases"].values():
            for values in case.values():
                self.assertEqual(values["base"], values["plus"])
