"""Keep the first signed-link probe and its new layout check separate."""
from dataclasses import replace
from functools import partial
from unittest import TestCase
from unittest.mock import patch

from . import trial_tree_rows as study
from collect import Invalid


class TreeRows(TestCase):
    def test_inherited_inputs_and_new_layouts(self):
        previous = study.trial_row_total
        self.assertEqual(study.CLIENTS["base"], previous.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], previous.CLIENTS.values())
        self.assertEqual(study.PANELS.keys(), previous.PANELS.keys() | {"branches"})
        prior = []
        for key, panel in previous.PANELS.items():
            self.assertEqual(replace(panel, clients=study.CLIENTS), study.PANELS[key])
            prior.extend(previous.cases(key))
        self.assertEqual(len(prior), 2146)
        cases = study.cases("branches")
        self.assertEqual(len(cases), 24)
        self.assertEqual({r["name"] for r in cases}, {"branch-layout/" + k for k in study.branch_layout.labels()})
        for field, count in (("binary", 4), ("stdin", 6)):
            digests = {r[field] for r in cases}
            self.assertEqual(len(digests), count)
            self.assertTrue(digests.isdisjoint(r[field] for r in prior))
        for cpu in (0, True, 2.0):
            with self.assertRaises(Invalid):
                study.read("branches", cpu)
        with patch.dict(study.PINS["branches"], {1: study.PINS["codebook"][1]}), self.assertRaises(Invalid):
            study.read("branches", 1)

    def test_signed_links_and_independent_controls(self):
        frozen = study.entry.model.read_model()
        for cpu in (1, 2):
            for key in ("controls", "walk", "scales"):
                groups = study.row_origins.checked(study.read(key, cpu), cpu, study.cases(key),
                                                   frozen, study.PANELS[key])
                for name, arms in groups.items():
                    for a, b in zip(arms["base"], arms["plus"], strict=True):
                        self.assertEqual(a["worker_ns"], b["worker_ns"], name)
                        self.assertEqual(a["activity"]["load_delay_x4"], b["activity"]["load_delay_x4"], name)
            cases = study.cases("codebook")
            panel = study.PANELS["codebook"]
            with self.assertRaisesRegex(Invalid, "protocol"):
                study.entry.checked(study.trial_row_total.read("codebook", cpu), cpu, cases, frozen, panel)
            groups = study.entry.checked(study.read("codebook", cpu), cpu, cases, frozen, panel)
            local, wide = (groups["codebook/rust-tree/19/" + k] for k in ("local", "global"))
            for run in range(2):
                self.assertGreater(wide["plus"][run]["worker_ns"], local["plus"][run]["worker_ns"])
                for arms in (local, wide):
                    self.assertGreater(arms["plus"][run]["activity"]["load_delay_x4"],
                                       arms["base"][run]["activity"]["load_delay_x4"])

    def test_held_out_tree_still_misses_the_largest_slowdowns(self):
        contrast = partial(study.trial_row_total.contrasts, name="branch-layout", study=study.branch_layout)
        data = study.automaton.evaluate(study.PANELS["branches"], partial(study.read, "branches"),
                                        study.cases("branches"), contrast)
        self.assertEqual(len(data["ratios"]), 12)
        self.assertEqual(len(data["methods"]["ratios"]), 12)
        for cpu in (1, 2):
            for build in study.branch_layout.BUILDS:
                pair = data["ratios"][build + "/19"][cpu]
                self.assertGreater(pair["native"], 1.5)
                self.assertLess(pair["plus"], 1.1)

    def test_full_replay(self):
        data = study.score()
        self.assertEqual(data.keys(), study.PANELS.keys())
        self.assertEqual(sum(r["launches"] for r in data.values()), 20_656)
        self.assertEqual(sum(map(sum, data["paired"]["repeats"]["correct_counts"])), 14_014)
        for key, panel in study.PANELS.items():
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            self.assertEqual(data[key]["clients"], study.CLIENTS)
            self.assertEqual(data[key]["registration"], panel.registration)
            self.assertFalse(data[key]["trusted_verdict_eligible"])
            if key != "paired":
                self.assertEqual(data[key]["launches"], 24 * len(study.cases(key)))
