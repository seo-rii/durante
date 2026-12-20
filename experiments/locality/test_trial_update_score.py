"""Keep development evidence, the transfer test and direct acquisition costs separate."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_update_score as study
from collect import Invalid


class Cost(TestCase):
    def test_both_repetitions_per_cpu_and_no_native_charge(self):
        def capture(cpu, name="p"):
            rows = [dict(case=name, arm=arm, cpu_ns=t, user_us=1, system_us=2) for arm, t in
                    (("native", 100), ("base", 1), ("plus", 6), ("plus", 2), ("base", 3))]
            return dict(meta=dict(cpu=cpu), rows=rows)

        runs = {cpu: capture(cpu) for cpu in (1, 3)}
        report = study.direct_cost(runs, (1, 3))
        self.assertEqual(report["combined"]["ratio"], 2)
        self.assertEqual(report["combined"]["total"]["base"], dict(cpu_ns=8, user_us=4, system_us=8))
        self.assertEqual(report["by_cpu"][3]["total"]["plus"]["cpu_ns"], 8)
        for bad in ({}, {1: capture(1)}, {3: capture(3), 1: capture(1)},
                    {1: capture(3), 3: capture(1)}, {1: capture(1), 3: capture(3, "q")}):
            with self.subTest(bad=bad), self.assertRaises(Invalid):
                study.direct_cost(bad, (1, 3))
        runs[1]["rows"].pop()
        with self.assertRaisesRegex(Invalid, "repetitions"):
            study.direct_cost(runs, (1, 3))


class FixedClients(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(study.candidate.trial_projection, "fit", side_effect=AssertionError("refit")), \
             patch.object(study.entry, "historical_groups", side_effect=AssertionError("different problems")):
            cls.report = study.score()

    def test_shared_worker_controls_are_counted_once(self):
        self.assertFalse(self.report["trusted_verdict_eligible"])
        self.assertEqual(self.report["authority"], "diagnostic_only")
        self.assertEqual(self.report["native_launches"], (40 + 64) * 8 * 6)
        self.assertEqual(self.report["worker_receipts"], (40 + 64) * 4)
        panels = self.report["panels"]
        self.assertEqual(set(panels), {"address", "motion", "updates"})
        for key, row in panels.items():
            n = 64 if key == "updates" else 40
            self.assertEqual(row["summary"]["cases"], n)
            self.assertEqual(row["direct"]["launches"], 24 * n)
            self.assertEqual(row["direct"]["clients"], study.pairs.PANELS[key].clients)
            self.assertEqual(len(row["times_ns"]), n)
        for name, first in panels["address"]["times_ns"].items():
            second = panels["motion"]["times_ns"][name]
            for arm in ("installed", "native"):
                self.assertEqual(first[arm], second[arm])

    def test_development_gains_include_two_new_false_timeouts(self):
        panels = self.report["panels"]
        for key, corrected, regressed, missed, count in (("address", 16, 0, 27, 7), ("motion", 36, 2, 7, 18)):
            row = panels[key]["summary"]
            changes = row["input_limits"]["changes_to_plus"]["base"]
            self.assertEqual((len(changes["corrected"]), len(changes["regressed"])), (corrected, regressed))
            errors = row["input_limits"]["stable_errors"]["plus"]
            self.assertEqual((errors["missed_timeouts"], errors["false_timeouts"]), (missed, regressed))
            self.assertEqual(row["timings"]["plus"]["within"]["130"], count)
        regressions = panels["motion"]["summary"]["input_limits"]["changes_to_plus"]["base"]["regressed"]
        self.assertEqual([(r["case"], r["ms"]) for r in regressions],
                         [("keyslots/gcc-packed/32768/spread", 16), ("keyslots/rust-packed/4096/spread", 16)])
        rows = panels["motion"]["times_ns"]
        dense, spread = (rows["keyslots/gcc-split/32768/" + k] for k in ("dense", "spread"))
        self.assertEqual(dense["installed"], spread["installed"])
        self.assertLessEqual(max(dense["plus"]), 16_000_000)
        self.assertGreater(min(spread["plus"]), 16_000_000)

    def test_no_submission_changes_on_the_new_problems(self):
        problems = self.report["new_problems"]
        self.assertEqual(set(problems), {"rainfall", "credits"})
        for name, missed, mixed, within in (("rainfall", 6, 2, 22), ("credits", 3, 4, 11)):
            result = problems[name]
            self.assertEqual(result["cases"], 32)
            self.assertEqual(result["submissions"]["excluded"], mixed)
            for arm in ("installed", "base", "plus"):
                self.assertEqual(result["submissions"]["correct_out_of_four"][arm],
                                 [missed, 0, 0, 0, 32 - missed - mixed])
                self.assertEqual(result["timings"][arm]["within"]["130"], within)
            for unit in ("input_limits", "submissions"):
                self.assertEqual(result[unit]["changes_to_plus"]["base"], dict(corrected=[], regressed=[]))
