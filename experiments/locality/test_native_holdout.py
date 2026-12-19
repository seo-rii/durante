"""Validate the archived native measurements without executing the solvers."""
from collections import Counter
import json
from unittest import TestCase

from experiments.locality import native_holdout as study


class NativeHoldout(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()

    def test_disjoint_registrations_and_repeat_boots(self):
        self.assertEqual(study.model.fingerprint(self.rows), study.REFERENCE)
        self.assertEqual(Counter(r["panel"] for r in self.rows),
                         {"deadline-accuracy": 14, "deadline-exact-one": 10,
                          "calibrated-limits": 2, "shape-calibration": 4})
        self.assertEqual(len({(r["binary_sha256"], r["input_sha256"]) for r in self.rows}), 30)
        self.assertEqual({r["case"] for r in self.rows if "peer_panel" in r},
                         {"threshold_runs/random", "fenwick/eleven_mib_repeat", "fenwick/long", "lookup/long"})
        for r in self.rows:
            self.assertEqual(study.digest(r["stdin"].encode()), r["input_sha256"])
            self.assertEqual(len(r["gce_samples_ns"]), 9)
            if "peer_panel" in r:
                self.assertNotEqual(r["peer_panel"], r["panel"])
                self.assertEqual(len(r["peer_samples_ns"]), 9)

    def test_sources_and_input_binding(self):
        sources = {(r["source"], r["source_sha256"]) for r in self.rows}
        self.assertEqual(len(sources), 7)
        for path, sha in sources:
            self.assertEqual(study.digest(study.registered(path, sha)), sha)
        changed = [dict(self.rows[0], stdin="0\n"), *self.rows[1:]]
        with self.assertRaisesRegex(ValueError, "different native holdout"):
            next(study.inputs(changed, None))

    def test_rejects_changed_schedule_cpu_and_output(self):
        spec = dict(case_id="test", program="solver", split="holdout", binary_sha256="elf", stdin="1", stdout="2")
        plan = dict(native_rounds=9, cases=[spec])
        files = {"inputs/" + study.digest(b"1"): b"1"}
        trials = []
        for i in range(9):
            files[f"native/{i:03d}/stdout"] = b"2"
            files[f"native/{i:03d}/stderr"] = b""
            trials.append(dict(sequence=i, round=i + 1, case_id="test", pid=i + 1, cpu_ns=3000,
                               user_us=2, sys_us=1, stdout_sha256=study.digest(b"2")))

        def samples(**updates):
            report = dict(plan_sha256="plan", affinity=[1], cgroup_cpus="1", steal_delta=0,
                          native=[dict(trials[0], **updates), *trials[1:]])
            files["summary.json"] = json.dumps(report).encode()
            return study.samples("panel", plan, "plan", files)

        self.assertEqual(samples()[0]["gce_samples_ns"], [3000] * 9)
        for key, value in dict(sequence=False, round=2, user_us=0, cpu_ns=3, stdout_sha256="bad").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                samples(**{key: value})
        files["native/008/stdout"] = b"3"
        with self.assertRaises(ValueError):
            samples()

    def test_rank_only_disjoint_samples_on_the_same_program_and_vm(self):
        first = dict(panel="a", binary_sha256="elf", gce_samples_ns=[90, 100, 110], peer_samples_ns=[200])
        second = dict(first, gce_samples_ns=[110, 120, 130], peer_samples_ns=[120])
        third = dict(panel="a", binary_sha256="elf", gce_samples_ns=[180])
        rows = [first, second, third, dict(third, panel="b"), dict(third, binary_sha256="other")]
        self.assertEqual(study.comparisons(rows, [130, 120, 130, 180, 180]),
                         dict(stable=2, stable_correct=1, repeated=2, both_within_30pct=1))
