"""Check the diagnostic against the unchanged worker inputs, prices and two native recordings."""
from dataclasses import replace
from hashlib import sha256
from unittest import TestCase

from . import default_model as model, trial_tested_reads as study
from collect import Invalid


class TestedReads(TestCase):
    def test_same_inputs_and_saved_client_as_reference(self):
        panel = study.PANELS["reuse"]
        self.assertEqual(panel, replace(study.saved.PANELS["reuse"], clients=study.CLIENTS, cpus=(0, 2)))
        self.assertEqual(study.CLIENTS["base"], study.saved.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], study.saved.CLIENTS.values())
        self.assertEqual(model.fingerprint(study.cases("reuse")), panel.registration)
        patch = model.HERE / "probe" / "tested-reads.patch"
        self.assertEqual(sha256(patch.read_bytes()).hexdigest(),
                         "c5326c5a60c5e2aed932b6c6f5bd9a17a346713cccc13a0165e3b15656445e8c")
        for cpu in (False, 0.0, 1, 3):
            with self.subTest(cpu=cpu), self.assertRaises(Invalid):
                study.read("reuse", cpu)
        with self.assertRaises(Invalid):
            study.read("compute", 0)
        with self.assertRaises(Invalid):
            study.cases("compute")

    def test_diagnostic_repeats_all_limits_and_preserves_the_baseline(self):
        report = study.score()
        self.assertIs(report["trusted_verdict_eligible"], False)
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual((report["worker_receipts"], report["native_launches"]), (256, 3072))
        direct = report["direct"]
        self.assertEqual((direct["cpus"], direct["clients"], direct["launches"]), ((0, 2), study.CLIENTS, 1536))
        replay = report["replay"]
        self.assertEqual(replay["native_launches"], 6144)
        self.assertEqual((len(replay["rows"]), replay["control_change"]["inputs"]), (64, 64))
        self.assertEqual(set(report["problems"]), {"recency", "subsetweights"})
        self.assertEqual([report["summary"]["timings"][arm]["within"]["130"] for arm in ("base", "plus")],
                         [36, 40])
        for phase, errors, correct in (("original", 14, 482), ("repeat", 17, 484), ("pooled", 14, 476)):
            submissions = replay["results"][phase]["submissions"]
            self.assertEqual(submissions["correct_out_of_four"]["installed"], [5, 0, 0, 0, 59])
            self.assertEqual(submissions["correct_out_of_four"]["base"], [5, 0, 0, 0, 59])
            self.assertEqual(submissions["correct_out_of_four"]["plus"], [3, 0, 0, 0, 61])
            changes = submissions["changes_to_plus"]["base"]
            self.assertEqual([(r["case"], r["ms"]) for r in changes["corrected"]],
                             [("recency/gcc-columns", 16), ("recency/rust-columns", 8)])
            self.assertEqual(changes["regressed"], [])
            inputs = replay["results"][phase]["input_limits"]
            self.assertEqual(inputs["correct_out_of_four"]["plus"], [errors, 0, 0, 0, correct])
            self.assertEqual(inputs["changes_to_plus"]["base"]["regressed"], [])

        # The alternate GCC prediction crosses 16 ms only on a mixed input.
        plus = report["timeout_inputs"]["pooled"]["clients"]["plus"]
        self.assertTrue(all(run["missed"] == 3 for run in plus["runs"]))
        gcc = next(r for r in plus["unmatched"] if r["program"] == "recency/gcc-columns" and r["ms"] == 16)
        self.assertEqual(gcc["timeouts"], ["recency/gcc-columns/524288/hot"])
        self.assertEqual(gcc["predictions"], [
            dict(run=i, mixed=["recency/gcc-columns/524288/uniform"], passed=[]) for i in range(4)])
