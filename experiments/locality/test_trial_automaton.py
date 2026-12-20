"""Verify transfer timing, the two row layouts and independent native references."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_automaton as study
from collect import Invalid


class AutomatonTransfer(TestCase):
    def test_distinct_programs_and_the_same_symbols(self):
        specs = study.cases()
        self.assertEqual(len(specs), 24)
        self.assertEqual(len({s["binary"] for s in specs}), 4)
        self.assertEqual({s["name"] for s in specs}, {"automaton/" + name for name in study.automaton.labels()})
        self.assertTrue({s["binary"] for s in specs}.isdisjoint(s["binary"] for s in study.entry.cases()))
        self.assertEqual(study.PANEL.clients, study.controls.PANEL.clients)
        for n, order in study.automaton.SAMPLES:
            payload, answer = study.automaton.generate(n, order)
            programs = [s for s in specs if s["name"].endswith(f"/{n}/{order}")]
            self.assertEqual(len(programs), 4)
            for field, raw in (("stdin", payload), ("stdout", answer)):
                self.assertEqual({s[field] for s in programs}, {study.controls.benchmark.sha(raw)})

    def test_global_to_local_ratio_keeps_the_same_build_and_cpu(self):
        rows = {}
        for s in study.cases():
            global_input = s["name"].endswith("/global")
            rows[s["name"]] = {
                cpu: dict(native_x2=10 * (cpu if global_input else 1),
                          base=dict(first_ns=100), plus=dict(first_ns=200 if global_input else 100))
                for cpu in study.PANEL.cpus
            }
        report = study.contrasts(rows)
        self.assertEqual(len(report["ratios"]), 12)
        for pair in report["ratios"].values():
            self.assertEqual(pair[1], dict(native=1, base=1, plus=2))
            self.assertEqual(pair[2], dict(native=2, base=1, plus=2))
        for arm in study.PANEL.clients:
            self.assertEqual(report["relative"][arm]["within"]["130"], 12)

    def test_archive_and_case_binding(self):
        for cpu in (True, 0, 3, 2.0):
            with self.assertRaises(Invalid):
                study.read(cpu)
        with patch.dict(study.PINS, {2: "0" * 64}), self.assertRaises(Invalid):
            study.read(2)
        with self.assertRaisesRegex(Invalid, "protocol"):
            study.entry.checked(study.read(1), 1, study.cases(), study.model.read_model(), study.controls.PANEL)
        report = study.score()
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["launches"], 576)
        self.assertEqual(len(report["cases"]), 24)
        for arm in study.PANEL.clients:
            self.assertEqual(report["absolute"][arm]["n"], 24)
            self.assertEqual(report["relative"][arm]["n"], 24)

    def test_contrasts_account_for_each_label_exactly_once(self):
        labels = dict.fromkeys("abcd")
        for pairs in ({"one": ("a", "b")}, {"one": ("a", "b"), "two": ("b", "d")},
                      {"one": ("a", "b"), "two": ("c", "e")}):
            with self.assertRaisesRegex(Invalid, "incomplete"):
                study.compare_pairs(labels, pairs)
