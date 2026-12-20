"""Check the signed back edge without changing the earlier grids or prices."""
from dataclasses import replace
from functools import partial
from unittest import TestCase
from unittest.mock import patch

from . import row_origins, trial_loop_rows as study, trial_run
from collect import Invalid


class LoopRows(TestCase):
    def test_only_the_client_changes(self):
        previous = study.previous
        self.assertEqual(study.CLIENTS["base"], previous.CLIENTS["plus"])
        self.assertEqual(study.CLIENTS["plus"], trial_run.BACKPORT_LOOP_ROWS)
        self.assertEqual(study.PANELS, {k: replace(v, clients=study.CLIENTS) for k, v in previous.PANELS.items()})
        self.assertIs(study.cases, previous.cases)
        for cpu in (0, True, 1.0):
            with self.assertRaises(Invalid):
                study.read("branches", cpu)
        with patch.dict(study.PINS["branches"], {1: previous.PINS["branches"][1]}), self.assertRaises(Invalid):
            study.read("branches", 1)

    def test_every_layout_separates_local_and_global_queries(self):
        previous = study.previous
        contrast = partial(previous.trial_row_total.contrasts, name="branch-layout", study=previous.branch_layout)
        report = previous.automaton.evaluate(study.PANELS["branches"], partial(study.read, "branches"),
                                             study.cases("branches"), contrast)
        self.assertEqual(len(report["methods"]["ratios"]), 12)
        self.assertEqual(len(report["ratios"]), 12)
        for build in previous.branch_layout.BUILDS:
            for cpu in (1, 2):
                ratio = report["ratios"][build + "/19"][cpu]
                self.assertLess(ratio["base"], 1.1)
                self.assertLess(ratio["base"], ratio["plus"])
                self.assertLess(ratio["plus"], ratio["native"])
                for order in ("local", "global"):
                    arms = report["cases"][f"branch-layout/{build}/19/{order}"][cpu]
                    self.assertGreater(min(arms["plus"]["delay"]), max(arms["base"]["delay"]))
        old, new = (report["absolute"][arm] for arm in ("base", "plus"))
        self.assertLess(new["worst"], old["worst"])
        self.assertEqual((old["within"]["130"], new["within"]["130"]), (14, 14))

    def test_assembly_controls_and_signed_fallthrough(self):
        frozen = study.entry.model.read_model()
        for cpu in (1, 2):
            for key in ("controls", "walk", "scales"):
                groups = row_origins.checked(study.read(key, cpu), cpu, study.cases(key), frozen, study.PANELS[key])
                for name, arms in groups.items():
                    for a, b in zip(arms["base"], arms["plus"], strict=True):
                        self.assertEqual(a["worker_ns"], b["worker_ns"], name)
                        self.assertEqual(a["activity"]["load_delay_x4"], b["activity"]["load_delay_x4"], name)
            cases, panel = study.cases("codebook"), study.PANELS["codebook"]
            with self.assertRaisesRegex(Invalid, "protocol"):
                study.entry.checked(study.previous.read("codebook", cpu), cpu, cases, frozen, panel)
            groups = study.entry.checked(study.read("codebook", cpu), cpu, cases, frozen, panel)
            for arm in study.CLIENTS:
                rows = [groups["codebook/rust-tree/19/" + k][arm] for k in ("local", "global")]
                self.assertGreater(min(r["worker_ns"] for r in rows[1]), max(r["worker_ns"] for r in rows[0]))

    def test_full_replay(self):
        result = study.score()
        self.assertEqual(result.keys(), study.PANELS.keys())
        self.assertEqual(sum(r["launches"] for r in result.values()), 20_656)
        self.assertEqual(sum(map(sum, result["paired"]["repeats"]["correct_counts"])), 14_014)
        for key, panel in study.PANELS.items():
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            self.assertEqual(result[key]["clients"], study.CLIENTS)
            self.assertEqual(result[key]["registration"], panel.registration)
            self.assertEqual(result[key]["authority"], "diagnostic_only")
            self.assertFalse(result[key]["trusted_verdict_eligible"])
