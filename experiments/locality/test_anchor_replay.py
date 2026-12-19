"""Check the union of native anchor runs and unused standalone pairs."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from experiments.locality import anchor_replay as study, revision


class Timing(TestCase):
    def test_compare_every_boot_including_half_nanosecond_medians(self):
        rows = [dict(case="shared", worker_ns=[[10, 11], [10, 10]], wait4_ns=[[10], [10]]),
                dict(case="worker", worker_ns=[[10], [15]]), dict(case="standalone", wait4_ns=[[5], [5]])]
        result = study.comparison(rows, [8, 12, 9], "worker_ns", "wait4_ns")
        # 8 ns meets 20% of 10 but misses 20% of 10.5.
        self.assertEqual(result["pairs"], 1)
        self.assertEqual(result["within_pct"], {"10": 0, "20": 0, "30": 1})
        worker = study.comparison(rows, [8, 12, 9], "worker_ns")
        self.assertEqual(worker["within_pct"], {"10": 0, "20": 1, "30": 2})
        self.assertEqual(worker["possible_pct"], {"10": 1, "20": 2, "30": 2})
        self.assertEqual(study.comparison(rows, [8, 12, 9], "wait4_ns")["misses_30pct"], ["standalone"])
        with self.assertRaises(ValueError):
            study.comparison(rows, [8, 12], "worker_ns")

    def test_integer_intersection_and_strict_separation(self):
        self.assertTrue(study.compatible([20, 30], 20))  # only 12 ns fits
        self.assertFalse(study.compatible([2, 3], 20))   # only 1.2 ns would fit
        rows = [dict(worker_ns=[[8, 10], [11]], wait4_ns=[[5], [8]]),
                dict(worker_ns=[[3], [4]], wait4_ns=[[5], [6]]),
                dict(worker_ns=[[8], [7]], wait4_ns=[[5], [6]])]
        self.assertEqual(study.timing_boundaries(rows)["worker_higher"], 1)
        self.assertEqual(study.timing_boundaries(rows)["worker_lower"], 1)


class Registration(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batches = [revision.read(path) for path in (study.ARCHIVE, *study.REPEATS)]

    def test_pinned_inputs_and_no_double_counting(self):
        rows = study.reference.checked(self.batches[0]["reference"])
        self.assertEqual(study.model.fingerprint(sorted((r["binary_sha256"], r["input_sha256"]) for r in rows)),
                         study.reference.PAIRS)
        self.assertEqual((len({r["binary_sha256"] for r in rows}), len({r["input_sha256"] for r in rows})), (10, 11))
        self.assertEqual(Counter(("worker_ns" in r, "wait4_ns" in r) for r in rows),
                         {(True, True): 9, (True, False): 6, (False, True): 12})
        self.assertEqual(Counter(len(t) for r in rows for t in r.get("worker_ns", [])), {8: 30})
        self.assertEqual(Counter(len(t) for r in rows for t in r.get("wait4_ns", [])), {5: 32, 7: 10})

    def test_frozen_first_prediction_and_stability(self):
        self.assertEqual(tuple(map(study.model.fingerprint, self.batches)), (
            "c410723749ef71b4b8842b14ac5bf20b37cd3a9a4f7556f742024250fb81af13",
            "07ea70224962139126803805a38195715979d55688bb86a8ad87d701cdce53fa",
            "3ecd6d838b50d47d6baf19fa8cd8f4864e266d4fb3652cc315cb518f8406b5c1"))
        result = study.score(*self.batches)
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual((result["pairs"], result["runs"], result["max_change_pct"]), (27, 3, 0.0619))
        self.assertEqual(result["first"], study.score(self.batches[0])["first"])
        for key, counts in (("worker", [13, 15, 15]), ("standalone", [12, 20, 21]), ("both", [3, 8, 9])):
            summary = result["first"][key]
            self.assertEqual([summary["within_pct"][t] for t in ("10", "20", "30")], counts)
        self.assertEqual(result["timing_boundaries"], dict(
            pairs=9, worker_higher=8, worker_lower=0, worker_over_standalone=[1.0409, 1.1016, 1.1362]))

    def test_no_reuse_or_mixing_between_inputs_and_paths(self):
        first, second, _ = self.batches
        with self.assertRaisesRegex(ValueError, "reused"):
            study.score(first, first)
        for key in ("reference", "rows"):
            changed = deepcopy(second)
            changed[key].reverse()
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(first, changed)
        for key in ("wait4_ns", "worker_ns"):
            changed = deepcopy(first)
            next(row for row in changed["reference"] if key in row)[key][0][0] += 1
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "anchor references"):
                study.score(changed)

    def test_selection_uses_complete_pairs_and_retains_first_source(self):
        prior = {("a", "x"), ("b", "y")}
        cases = {name: dict(stdin="inputs/" + name, elf_sha256="a", stdin_sha256=name, expected_sha256="ok")
                 for name in ("x", "y")}
        reg = dict(payload={"bin/x": "a", "bin/y": "a", "inputs/x": "x", "inputs/y": "y"})
        plans = {key: (reg, {"cases": cases}) for key in ("first", "second")}
        self.assertEqual(study.reference.select(plans, prior), {("a", "y"): ("first", "y", "y", "ok")})
        with self.assertRaisesRegex(ValueError, "unknown"):
            study.reference.select(plans, {("a", "x")})
        cases["y"]["elf_sha256"] = "b"
        with self.assertRaisesRegex(ValueError, "payload"):
            study.reference.select(plans, prior)
