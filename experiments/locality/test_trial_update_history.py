"""Only the original worker controls can select the extra deadlines."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_update_history as study
from collect import Invalid


class Selection(TestCase):
    def test_window_registration_checks_the_executable_and_both_streams(self):
        _, specs = study.windows.replay.registered()
        direct = study.pairs.cases("paired")
        study.check_selection(specs, direct)
        i = next(i for i, row in enumerate(direct) if row["name"] == specs[0]["case"])
        for field in ("name", "binary", "stdin", "stdout"):
            with self.subTest(field=field), self.assertRaisesRegex(Invalid, "programs"):
                study.check_selection(specs, direct[:i] + [dict(direct[i], **{field: "altered"})] + direct[i + 1:])
        with self.assertRaisesRegex(Invalid, "programs"):
            study.check_selection(specs + specs[:1], direct)

    def test_no_mixing_adjusted_and_original_prices(self):
        with self.assertRaisesRegex(Invalid, "clients"):
            study.windows.examine({}, [], dict(changed={}, readings={"installed": {}}), {}, {},
                                  clients=study.comparison.CLIENTS)


class Replay(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(study.candidate.trial_projection, "fit", side_effect=AssertionError("recalibration")), \
             patch.object(study.change, "adjusted", side_effect=AssertionError("different prices")):
            cls.result = study.score()

    def test_all_direct_runs_count_for_cost_but_only_eligible_runs_have_worker_votes(self):
        self.assertFalse(self.result["trusted_verdict_eligible"])
        self.assertEqual(self.result["authority"], "diagnostic_only")
        self.assertEqual(self.result["clients"]["plus"], study.pairs.MOTION)
        self.assertEqual(self.result["worker_receipts"], 4 * 1924)
        self.assertEqual(self.result["native_launches"], 6 * 8 * 1924)
        self.assertEqual(self.result["direct_cost"]["cases"], 2084)
        self.assertEqual(self.result["direct_cost"]["launches"], 8 * 1964 + 24 * 120)
        rows = self.result["original"]
        self.assertEqual({k: v["cases"] for k, v in rows.items()},
                         dict(history=1660, prospective=72, unseen=72, paired=1804,
                              branches=24, xornearest=24, changes=72))
        for key, raw in self.result["direct"].items():
            self.assertEqual(raw["clients"], study.pairs.CLIENTS)
            self.assertEqual(raw["cpus"], (1, 3))
            cost = rows[key]["cost"]["metered_cpu_ns"]
            for arm in study.pairs.CLIENTS:
                total = raw["cost"]["combined"]["total"][arm]["cpu_ns"]
                if key == "paired":
                    self.assertGreater(total, cost[arm])
                else:
                    self.assertEqual(total, cost[arm])

    def test_the_two_repeats_do_not_change_the_original_grid(self):
        selected = self.result["selected"]
        self.assertEqual((selected["inputs"], selected["problems"], selected["native_launches"]),
                         (1408, 48, 53136))
        for key, confirmed in (("first", 76), ("repeat", 75), ("pooled", 69)):
            report = selected[key]
            self.assertEqual(report["submissions"], 612)
            self.assertEqual(report["matched"]["confirmed"], confirmed)
            self.assertEqual(sum(report["matched"].values()), 110)
            for label, count in (("targeted", 110), ("others", 310), ("controls", 192)):
                pred = report["predictions"][label]
                for arm in ("base", "plus", "installed"):
                    self.assertEqual(sum(pred["correct_out_of_four"][arm]) + pred["excluded"], count)
        paired = self.result["original"]["paired"]
        self.assertEqual(paired["submissions"]["correct_out_of_four"]["installed"][0], 57)
        self.assertEqual(sum(paired["submissions"]["correct_out_of_four"]["installed"]), 1886)
        for arm in ("base", "plus"):
            self.assertEqual(paired["submissions"]["correct_out_of_four"][arm], [55, 0, 0, 0, 1831])
            pooled = selected["pooled"]["predictions"]
            self.assertEqual(pooled["targeted"]["correct_out_of_four"][arm], [67, 0, 0, 1, 15])
            self.assertEqual(pooled["others"]["correct_out_of_four"][arm], [43, 0, 0, 0, 232])
            self.assertEqual(pooled["controls"]["correct_out_of_four"][arm], [0, 0, 0, 0, 192])
        for key, result in self.result["original"].items():
            for unit in ("input_limits", "submissions"):
                with self.subTest(panel=key, unit=unit):
                    self.assertEqual(result[unit]["changes_to_plus"]["base"], dict(corrected=[], regressed=[]))
