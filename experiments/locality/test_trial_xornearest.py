"""Keep all nearest-XOR inputs and both worker orders independent of the earlier workloads."""
from copy import deepcopy
from functools import partial
from unittest import TestCase
from unittest.mock import patch

from . import trial_projection, trial_xornearest as study, trial_v15r1 as worker
from collect import Invalid


class NewKeys(TestCase):
    def test_new_programs_answers_and_deadlines(self):
        earlier = study.trial_row_total
        previous = [spec for k in earlier.PANELS for spec in earlier.cases(k)]
        previous.extend(dict(binary=r["binary_sha256"], stdin=r["input_sha256"]) for r in worker.packets("branches"))
        self.assertEqual(len(previous), 2170)
        samples = study.cases("xornearest")
        self.assertEqual({s["name"] for s in samples}, {"xornearest/" + name for name in study.xornearest.labels()})
        for key, expected in (("binary", 4), ("stdin", 6)):
            digests = {s[key] for s in samples}
            self.assertEqual(len(digests), expected)
            self.assertTrue(digests.isdisjoint(s[key] for s in previous))
        registered = worker.packets("xornearest")
        self.assertEqual(len({r["packet"] for r in registered}), 24)
        self.assertEqual(len({h for r in registered for h in r["fixed"]}), 192)
        for cpu in (0, 2):
            self.assertEqual(worker.schedule("xornearest-native", cpu), registered)
            order = worker.schedule("xornearest", cpu)
            for i in range(0, 24, 2):
                pair = registered[i:i + 2]
                self.assertEqual(order[i:i + 2], pair if cpu == 0 else pair[::-1])
                self.assertEqual(order[i + 24:i + 26], pair[::-1] if cpu == 0 else pair)
        with self.assertRaises(Invalid):
            study.cases("branches")
        for cpu in (0, True, 1.0):
            with self.assertRaises(Invalid):
                study.read("xornearest", cpu)

    def test_archive_order_and_reused_responses(self):
        for key, wrong in zip(worker.XOR, worker.BRANCHES, strict=True):
            data = worker.read(key, 0)
            seen = set()
            worker.checked(data, key, 0, seen)
            with self.assertRaisesRegex(Invalid, "reused"):
                worker.checked(data, key, 0, seen)
            with self.assertRaisesRegex(ValueError, "wrong accepted result|different metered requests"):
                worker.checked(worker.read(wrong, 0), key, 0, set())
            data["rows"].reverse()
            with self.assertRaises(Invalid):
                worker.checked(data, key, 0, set())
        with patch.dict(study.PINS, {1: study.PINS[2]}), self.assertRaisesRegex(Invalid, "archive"):
            study.read("xornearest", 1)

    def test_worker_pair_must_match_the_binary_input_and_answer(self):
        group, _ = study.trial_branch_worker.paired(worker.XOR)
        reader = partial(study.read, "xornearest")
        batches = {"xornearest": group}
        for field in ("binary", "stdin", "stdout"):
            specs = deepcopy(study.cases("xornearest"))
            specs[0][field] = "0" * 64
            with self.assertRaisesRegex(Invalid, "worker case"):
                study.comparison.collect(batches, study.PANEL, specs, reader, study.model.read_model())

    def test_fixed_clock_and_complete_measurements(self):
        with patch.object(trial_projection, "fit", side_effect=AssertionError("unexpected calibration")):
            report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["native_launches"], 1152)
        self.assertEqual(report["cost"]["receipts"], 96)
        self.assertEqual(report["worker_cpus"], (0, 2))
        self.assertEqual(report["diagnostic_cpus"], (1, 2))
        direct = report["direct"]
        self.assertEqual(direct["launches"], 576)
        self.assertEqual(direct["clients"], study.CLIENTS)
        for arm in study.CLIENTS:
            self.assertEqual(direct["absolute"][arm]["within"]["130"], 11)
            self.assertEqual(direct["relative"][arm]["within"]["130"], 21)
        self.assertEqual(report["matched"]["cases"], 24)
        for name, n in (("input_limits", 192), ("submissions", 32)):
            grid = report["matched"][name]
            for rows in grid["first"].values():
                self.assertEqual([s["n"] + grid["excluded"] for s in rows], [n, n])
            for counts in grid["correct_out_of_four"].values():
                self.assertEqual(sum(counts) + grid["excluded"], n)
