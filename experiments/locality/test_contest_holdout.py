"""Check the original standalone registrations without executing guests."""
from collections import Counter
import json
from unittest import TestCase, mock

from experiments.locality import contest_holdout as study, transfer


class ContestHoldout(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()

    def test_registered_milan_inputs_and_repeats(self):
        transfer.check_reference(study, self.rows)
        self.assertEqual(Counter(r["panel"] for r in self.rows),
                         {"contest-deadlines": 10, "contest-warm": 12, "contest-batch": 10, "contest-scale": 4})
        self.assertEqual(Counter(r["problem"] for r in self.rows),
                         dict(rice=2, wall=7, money=6, plane=3, dreaming=6, posterize=6, scrivener=6))
        self.assertEqual(len({r["input_sha256"] for r in self.rows}), 36)
        self.assertTrue(study.NAMED.isdisjoint(r["input_sha256"] for r in self.rows))
        reused = {"rice/scattered_gaps", "money/dense_scrambled",
                  "scrivener/interwoven_pages", "scrivener/bookmarked_chapters"}
        self.assertTrue(reused.isdisjoint(r["case"] for r in self.rows))
        self.assertEqual(sum(len(r["gce_samples_ns"]) for r in self.rows), 376)
        self.assertEqual(sum(len(r.get("peer_samples_ns", [])) for r in self.rows), 286)
        for r in self.rows:
            if r["panel"] == "contest-deadlines":
                self.assertEqual(len(r["gce_samples_ns"]), 9)
                self.assertNotIn("peer_samples_ns", r)
            else:
                self.assertEqual(r["peer_panel"], r["panel"] + "-repeat")
                self.assertEqual(len(r["gce_samples_ns"]), 11)
                self.assertEqual(len(r["peer_samples_ns"]), 11)

    def test_sources_and_registration_before_build(self):
        sources = {(r["source"], r["source_sha256"], r["binary_sha256"]) for r in self.rows}
        self.assertEqual(len(sources), 7)
        for path, sha, _ in sources:
            self.assertEqual(study.digest(study.registered(path, sha)), sha)
        for key in ("binary_sha256", "input_sha256", "expected_sha256", "gce_samples_ns", "peer_samples_ns"):
            changed = [*self.rows[:-1], {**self.rows[-1], key: None}]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different contest holdout"):
                next(study.inputs(changed, None))


class NativeReceipt(TestCase):
    def setUp(self):
        key, oracle = study.digest(b"1"), study.digest(b"2")
        self.plan = dict(native_rounds=3, cases=[
            dict(case_id="case", split="holdout", stdin_sha256=key, stdout_sha256=oracle)])
        self.receipts = {"inputs/" + key: key}
        self.report = dict(plan_sha256="plan", affinity=[1], cgroup_cpus="1", steal_delta=0, native=[])
        for i in range(3):
            self.receipts[f"native/{i:03d}/stdout"] = oracle
            self.receipts[f"native/{i:03d}/stderr"] = study.digest(b"")
            self.report["native"].append(dict(case_id="case", sequence=i, round=i + 1, pid=i + 1, stdout_sha256=oracle,
                                              user_us=2, sys_us=1, cpu_ns=3000))

    def samples(self, **changes):
        files = {**self.receipts, "summary.json": json.dumps({**self.report, **changes}).encode()}
        return study.samples(self.plan, "plan", files)

    def test_reused_boot_is_not_a_repetition(self):
        platform = dict(cpu_platform="AMD Milan", machine_type="n2d-standard-4", threads_per_core=1, creation="same")
        record = dict(platform=platform, input_sources_sha256={"experiments/contest_warm/plan.json": "pin"})
        with mock.patch.object(study, "STUDIES", {"contest-warm": ("a", "b")}), \
                mock.patch.object(study, "prior_inputs", return_value=set()), \
                mock.patch.object(study, "collection", return_value=("base", record)), \
                mock.patch.object(study, "registered", return_value=b'{"native_rounds":11}'), \
                mock.patch.object(study, "files"), mock.patch.object(study, "samples"), \
                self.assertRaisesRegex(ValueError, "repeated contest acquisition"):
            study.references()

    def test_exact_rounds_and_host(self):
        self.assertEqual(self.samples(), {"case": [3000] * 3})
        for key, value in dict(native=self.report["native"][:-1], affinity=[0], cgroup_cpus="0",
                               plan_sha256="other", steal_delta=1).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.samples(**{key: value})

    def test_reject_wrong_trial_or_bytes(self):
        trials = self.report["native"]
        for key, value in dict(sequence=False, round=2, case_id="wrong", pid=0, cpu_ns=3, user_us=0,
                               sys_us=True, stdout_sha256="wrong").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.samples(native=[{**trials[0], key: value}, *trials[1:]])
        for key in ("inputs/" + study.digest(b"1"), "native/002/stdout", "native/002/stderr"):
            original = self.receipts[key]
            self.receipts[key] = study.digest(b"changed")
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.samples()
            self.receipts[key] = original
