"""Compare the two endpoints directly, without summing incremental speedups."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import trial_final_rows as study, trial_run
from collect import Invalid


class FinalRows(TestCase):
    def test_registered_endpoints(self):
        self.assertEqual(study.CLIENTS["base"], study.trial_rows.CLIENTS["base"])
        self.assertEqual(study.CLIENTS["plus"], trial_run.BACKPORT_LOOP_ROWS)
        earlier = study.trial_loop_rows
        self.assertEqual(study.PANELS, {k: replace(p, clients=study.CLIENTS) for k, p in earlier.PANELS.items()})
        self.assertIs(study.cases, earlier.cases)
        with patch.dict(study.PINS["branches"], {1: earlier.PINS["branches"][1]}), self.assertRaises(Invalid):
            study.read("branches", 1)
        with patch.object(study, "read", earlier.read), self.assertRaisesRegex(Invalid, "protocol"):
            study.additional()

    def test_additional_inputs_and_unequal_native_repetition_count(self):
        result = study.additional()
        self.assertEqual(result["cases"], 206)
        self.assertEqual(result["panels"].keys(), study.PANELS.keys() - {"paired"})
        for arm, hits in (("base", 77), ("plus", 108)):
            timing = result["timings"][arm]
            self.assertEqual(timing["n"], 206)
            self.assertEqual(timing["within"]["130"], hits)
            self.assertEqual(sum(p[arm]["within"]["130"] for p in result["panels"].values()), hits)
            self.assertEqual(result["panels"]["branches"][arm]["within"]["130"], 14 if arm == "base" else 13)
        raw = {arm: [] for arm in ("native", *study.CLIENTS)}
        for key, panel in study.PANELS.items():
            if key != "paired":
                for cpu in panel.cpus:
                    for row in study.read(key, cpu)["rows"]:
                        raw[row["arm"]].append(row["cpu_ns"])
        self.assertEqual(len(raw["native"]), 16 * 206)
        for arm in study.CLIENTS:
            self.assertEqual(len(raw[arm]), 4 * 206)
            self.assertEqual(sum(raw[arm]), result["metered_cpu_ns"][arm])
            self.assertAlmostEqual(result["mean_over_native"][arm],
                                   (sum(raw[arm]) / len(raw[arm])) / (sum(raw["native"]) / len(raw["native"])))

    def test_full_replay(self):
        report = study.score()
        self.assertEqual(report.keys(), study.PANELS.keys())
        self.assertEqual(sum(p["launches"] for p in report.values()), 20_656)
        self.assertEqual(sum(map(sum, report["paired"]["repeats"]["correct_counts"])), 14_014)
        for key, panel in study.PANELS.items():
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            self.assertEqual(report[key]["registration"], panel.registration)
            self.assertEqual(report[key]["clients"], study.CLIENTS)
            self.assertEqual(report[key]["authority"], "diagnostic_only")
            self.assertFalse(report[key]["trusted_verdict_eligible"])
