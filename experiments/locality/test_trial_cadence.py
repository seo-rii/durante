"""Keep cadence evidence bound to its inputs, client builds and native brackets."""
from contextlib import redirect_stderr
from dataclasses import replace
import io
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from . import trial_cadence as study
from collect import Invalid


class CadenceInputs(TestCase):
    def test_only_the_candidate_changes(self):
        self.assertEqual(set(study.PANELS), {"paired", "controls", "transfer"})
        for key, panel in study.PANELS.items():
            prior = study.trial_origins.PANELS[key]
            self.assertEqual(replace(panel, clients=prior.clients), prior)
            self.assertEqual(panel.clients["base"], prior.clients["base"])
            self.assertNotEqual(panel.clients["plus"], prior.clients["plus"])
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            for cpu in (True, float(panel.cpus[0]), -1):
                with self.assertRaises(Invalid):
                    study.read(key, cpu)
        with self.assertRaises(Invalid):
            study.read("unknown", 0)
        with patch.dict(study.PINS["controls"], {1: "x"}), self.assertRaises(Invalid):
            study.read("controls", 1)

    def test_crossed_archives_do_not_score(self):
        frozen = study.entry.model.read_model()
        for key, cases in (("controls", study.row_origins.cases), ("transfer", study.trial_automaton.cases)):
            data = study.read(key, 1)
            with self.assertRaisesRegex(Invalid, "protocol"):
                study.entry.checked(data, 1, cases(), frozen, study.trial_origins.PANELS[key])
            other = "controls" if key == "transfer" else "transfer"
            with self.assertRaisesRegex(Invalid, "protocol"):
                study.entry.checked(data, 1, cases(), frozen, study.PANELS[other])
        with self.assertRaisesRegex(Invalid, "non-delay"):
            data = study.read("controls", 1)
            data["rows"][4]["activity"]["pressure_x128"] += 1
            study.row_origins.checked(data, 1, study.row_origins.cases(), frozen, study.PANELS["controls"])

    def test_capture_requires_a_cohort_and_one_of_its_cpus(self):
        def invoke(*args):
            with patch("sys.argv", ["trial_cadence", *args]), redirect_stderr(io.StringIO()):
                study.entry.command_line("cadence", study.PANELS["paired"], study.score, cohorts=study.PANELS)

        paths = ["--capture", "data", "--drrun", "run", "--base", "a", "--plus", "b"]
        with patch.object(study.entry, "capture") as capture:
            for args in (["--cohort", "paired"], [*paths, "--cpu", "1"],
                         [*paths, "--cohort", "unknown", "--cpu", "0"],
                         [*paths, "--cohort", "controls", "--cpu", "0"],
                         [*paths, "--cohort", "paired", "--cpu", "2"]):
                with self.assertRaises(SystemExit) as err:
                    invoke(*args)
                self.assertEqual(err.exception.code, 2)
            capture.assert_not_called()
            for key, panel in study.PANELS.items():
                cpu = panel.cpus[0]
                invoke(*paths, "--cohort", key, "--cpu", str(cpu))
                capture.assert_called_with(cpu, Path("run").resolve(),
                                           {"base": Path("a").resolve(), "plus": Path("b").resolve()},
                                           Path("data"), panel)

    def test_replay_keeps_all_inputs_and_discloses_builds(self):
        report = study.score()
        self.assertEqual(report.keys(), study.PANELS.keys())
        for key, count in (("paired", 15_712), ("controls", 1104), ("transfer", 576)):
            self.assertEqual(report[key]["clients"], study.CLIENTS)
            self.assertEqual(report[key]["registration"], study.PANELS[key].registration)
            self.assertFalse(report[key]["trusted_verdict_eligible"])
            self.assertEqual(report[key]["launches"], count)
        self.assertEqual(sum(map(sum, report["paired"]["repeats"]["correct_counts"])), 14_014)
        for name in study.CLIENTS:
            self.assertEqual(report["controls"]["screen"][name]["n"], 34)
            self.assertEqual(report["controls"]["interleave"][name]["n"], 12)
            self.assertEqual(report["transfer"]["relative"][name]["n"], 24)
