"""Replay each intervention twice without substituting an earlier sample or verdict."""
from unittest import TestCase
from unittest.mock import patch

from . import revision, trial_access_pilots as study
from collect import Invalid


class AccessPilots(TestCase):
    def check_both_rounds(self, name, cpus, before, after):
        report = study.score(name)
        self.assertEqual(report["direct_cpus"], cpus)
        self.assertEqual(report["worker_cpus"], (0, 2))
        self.assertEqual(report["clients"], dict(installed=study.model.R1_CLIENT, base=before, plus=after))
        self.assertTrue(report["development_only"])
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual((report["problems"], report["cases"], report["unique_streams"]), (4, 128, 20_480))
        self.assertEqual((report["metered_launches"], report["native_controls"]), (2048, 4096))
        self.assertEqual(len(report["rounds"]), 2)
        for run in report["rounds"]:
            self.assertEqual(run["grids"].keys(), {"original", "windows"})
            for grid, n in (("original", 128), ("windows", 64)):
                rows = run["grids"][grid]["rows"]
                self.assertEqual(len(rows), n)
                self.assertTrue(all(len(peaks) == 4 for r in rows for peaks in r["peaks_ns"].values()))
        return report["rounds"]

    def test_only_the_checked_rust_submission_crosses_new_limits_after_the_spill(self):
        rounds = self.check_both_rounds("spill", (4, 6), study.previous.CLIENTS["plus"], study.SPILL)
        for run in rounds:
            for grid, deadlines in (("original", [32]), ("windows", [24, 28])):
                changes = run["grids"][grid]["changes"]["base"]
                fixed = changes["submissions"]["corrected"]
                self.assertEqual([(r["case"], r["ms"]) for r in fixed],
                                 [("zonecut/rust-direct", ms) for ms in deadlines])
                self.assertEqual([r["matching_inputs"] for r in changes["corrected_timeouts"]],
                                 [["zonecut/rust-direct/2097152/global"]] * len(fixed))
                self.assertEqual(len(changes["input_limits"]["corrected"]), 3)
                self.assertEqual(changes["submissions"]["regressed"], [])
                self.assertEqual(changes["input_limits"]["regressed"], [])

    def test_remapping_recovers_the_same_six_limits_in_both_rounds(self):
        rounds = self.check_both_rounds("remap", (1, 3), study.SPILL, study.REMAP)
        price, ids = "pricebook/gcc-prepriced", "recentids/gcc-mapped"
        expected = {"original": [(ids, 32)],
                    "windows": [(price, 24), (price, 28), (ids, 20), (ids, 24), (ids, 28)]}
        for run in rounds:
            separated = [r for r in run["differences"] if r["direction"] != "overlap"]
            self.assertEqual(len(separated), 16)
            self.assertTrue(all(r["direction"] == "higher" for r in separated))
            for build in (price, ids):
                self.assertEqual(sum(r["case"].startswith(build + "/") for r in separated), 8)
            for grid, fixes in expected.items():
                changes = run["grids"][grid]["changes"]["base"]
                for rows in (changes["submissions"]["corrected"], changes["corrected_timeouts"]):
                    self.assertEqual([(r["case"], r["ms"]) for r in rows], fixes)
                for row in changes["corrected_timeouts"]:
                    pattern = "global" if row["case"] == price else "uniform"
                    self.assertIn(f'{row["case"]}/2097152/{pattern}', row["matching_inputs"])
                self.assertEqual(len(changes["input_limits"]["corrected"]), 2 if grid == "original" else 7)
                self.assertEqual(changes["submissions"]["regressed"], [])
                self.assertEqual(changes["input_limits"]["regressed"], [])

    def test_one_check_recovers_seven_limits_on_two_rust_builds_in_both_rounds(self):
        rounds = self.check_both_rounds("guard", (1, 3), study.REMAP, study.GUARD)
        price, ids = "pricebook/rust-prepriced", "recentids/rust-mapped"
        late = {price: price + "/2097152/global", ids: ids + "/2097152/uniform"}
        expected = {"original": [(price, 32), (ids, 32)],
                    "windows": [(price, 24), (price, 28), (ids, 20), (ids, 24), (ids, 28)]}
        for run in rounds:
            for grid, fixes in expected.items():
                changes = run["grids"][grid]["changes"]["base"]
                for rows in (changes["submissions"]["corrected"], changes["corrected_timeouts"]):
                    self.assertEqual([(r["case"], r["ms"]) for r in rows], fixes)
                for row in changes["corrected_timeouts"]:
                    self.assertIn(late[row["case"]], row["matching_inputs"])
                self.assertEqual(len(changes["input_limits"]["corrected"]), 4 if grid == "original" else 8)
                self.assertEqual(changes["submissions"]["regressed"], [])
                self.assertEqual(changes["input_limits"]["regressed"], [])

    def test_cannot_switch_pilots_or_mix_orders(self):
        data = revision.read(study.model.HERE / "spill-pilot.json.gz")
        with patch.object(revision, "read", return_value=data), self.assertRaises(Invalid):
            study.score("remap")
        data = revision.read(study.model.HERE / "remap-pilot.json.gz")
        with patch.object(revision, "read", return_value=data), self.assertRaises(Invalid):
            study.score("guard")
        with self.assertRaises(Invalid):
            study.score("other")
        for cpus in ((4, 6), (1, 3)):
            with self.assertRaises(Invalid):
                study.predictions(dict.fromkeys(reversed(cpus)), cpus, {"original": (), "windows": ()})
