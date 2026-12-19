"""Check the single-boot comparison, worker identities and per-run accounting."""
from copy import deepcopy
from unittest import TestCase

from experiments.locality import snapshot_replay as study
from experiments.locality.revision import read


class Comparisons(TestCase):
    def test_strict_order_requires_disjoint_ranges_and_a_strict_prediction(self):
        rows = [dict(gce_samples_ns=times) for times in ([8, 10, 12], [12, 14, 16], [18, 20, 22])]
        outcome = study.compare(rows, [9, 16, 16])
        self.assertEqual((outcome["ordered"], outcome["correct"]), (2, 1))
        self.assertEqual(outcome["within_pct"], {"10": 1, "20": 3, "30": 3})
        self.assertEqual(study.compare(rows, [10, 14, 20])["correct"], 2)
        with self.assertRaises(ValueError):
            study.compare(rows, [10, 14])

    def test_64ms_is_inclusive_and_only_native_finishes_are_registered(self):
        limit = study.LIMIT_NS
        case = dict(gce_samples_ns=[limit - 1, limit, limit])
        self.assertEqual(study.compare([case], [limit])["hypothetical_64ms_false_timeouts"], 0)
        self.assertEqual(study.compare([case], [limit + 1])["hypothetical_64ms_false_timeouts"], 1)
        case["gce_samples_ns"][-1] += 1
        with self.assertRaisesRegex(ValueError, "native finishes"):
            study.compare([case], [limit])


class Registered(TestCase):
    def setUp(self):
        self.data = read(study.ARCHIVE)
        self.second, self.third = map(read, study.REPEATS)

    def test_different_solver_replays_and_single_boot_diagnostic(self):
        runs = self.data, self.second, self.third
        self.assertEqual(tuple(map(study.model.fingerprint, runs)), (
            "2a27e29b18ee929a5e0e6f78ced99d9ef466ed869ec6ca23d91ab0bc7b7ef5b9",
            "bb800dc90c26bce49feb93a9b8879cab61c1cc30b1dc1e5b3ee6c64e6de479f0",
            "25621c6780d42f8844825a941361b6a140ff2da2b3d4f33c4b65b98d981f372c",
        ))
        score = study.score(*runs)
        self.assertEqual(score["first"], dict(
            n=4, ordered=6, correct=6, within_pct={"10": 0, "20": 0, "30": 1},
            hypothetical_64ms_false_timeouts=2))
        self.assertEqual(score["max_change_pct"], 0.02417)

    def test_single_run_preserved_when_adding_repeats(self):
        first = study.score(self.data)
        full = study.score(self.data, self.second, self.third)
        self.assertEqual((full["authority"], full["boots"], full["runs"]), ("diagnostic_only", 1, 3))
        self.assertEqual((full["first"]["n"], full["first"]["ordered"]), (4, 6))
        self.assertEqual(first["first"], full["first"])
        for name, row in full["cases"].items():
            self.assertEqual(len(row["estimated_ns"]), 3)
            self.assertEqual(first["cases"][name]["estimated_ns"], row["estimated_ns"][:1])
            self.assertEqual(row["median_ns"], sorted(row["wait4_ns"])[1])

    def test_reject_changed_input_or_cpu_reference_on_repeat(self):
        for key in ("reference", "rows"):
            modified = deepcopy(self.second)
            modified[key].reverse()
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(self.data, modified)
        self.second["reference"][0]["gce_samples_ns"][0] += 1
        with self.assertRaisesRegex(ValueError, "references"):
            study.score(self.data, self.second)

    def test_reject_copied_receipt_and_modified_output(self):
        self.second["rows"][0] = self.data["rows"][0]
        with self.assertRaisesRegex(ValueError, "reused worker receipt"):
            study.score(self.data, self.second)
        self.third["rows"][2]["stdout_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "output"):
            study.score(self.data, self.third)
