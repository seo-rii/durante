"""Replay completed size-transfer captures without executing a guest."""
from collections import Counter
from copy import deepcopy
from statistics import median
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import default_model as m, revision, size_transfer as study


class SizeTransfer(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(m.HERE / "size-transfer.json.gz")
        cls.rows = study.validate(cls.data)

    def test_registered_solvers_receive_distinct_inputs(self):
        self.assertEqual(m.fingerprint(self.data),
                         "e26286810aadc1df7a8baeff9964322508659b887944ce2d8f2a5effb40b4a30")
        self.assertEqual(Counter((r["panel"], r["language"]) for r in self.rows),
                         {(panel, lang): count // 2 for panel, (_, _, count) in study.PANELS.items()
                          for lang in study.LANGUAGES})
        for key in ("case", "input_sha256", "request_sha256", "expected_sha256"):
            self.assertEqual(len({r[key] for r in self.rows}), 52)
        prior = m.native.load(m.HERE / "native216.jsonl")[1]
        solvers = {tuple(r[k] for k in study.SOLVER) for r in self.rows}
        self.assertEqual(len(solvers), 11)
        self.assertTrue(solvers <= {tuple(r[k] for k in study.SOLVER) for r in prior})
        self.assertTrue({r["input_sha256"] for r in self.rows}.isdisjoint(r["input_sha256"] for r in prior))
        for row in self.rows:
            self.assertEqual(len(row["gce_samples_ns"]), 7)
            self.assertTrue(all(type(ns) is int and ns > 0 for ns in row["gce_samples_ns"]))

    def test_reject_changed_registration_sample_or_measurement_even_with_a_new_checksum(self):
        for key, value in (("expected_sha256", "0" * 64), ("binary_sha256", "0" * 64),
                           ("input_sha256", "0" * 64), ("gce_samples_ns", [1] * 7),
                           ("first", "v14"), ("v14", {}), ("rep_locality", {})):
            data = deepcopy(self.data)
            data["rows"][0][key] = value
            data["rows_sha256"] = m.fingerprint(data["rows"])
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.validate(data)
        for rows in (self.rows[1:], self.rows[::-1], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                study.validate(dict(self.data, rows=rows, rows_sha256=m.fingerprint(rows)))
        for key, value in (("clock", 1), ("aslr_disabled", False), ("client", "wrong")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.validate(dict(self.data, meta=dict(self.data["meta"], **{key: value})))

    def test_native_cpu_selects_groups_and_local_cpu_only_measures_cost(self):
        result = study.score(self.data)
        self.assertEqual([result[k]["n"] for k in ("all", "at_most_100ms", "at_least_100ms")], [52, 27, 25])
        self.assertEqual({k: v["n"] for k, v in result["by_language"].items()}, {"CPP20": 26, "RUST2024": 26})
        self.assertEqual(Counter(r["language"] for r in self.rows if median(r["gce_samples_ns"]) >= 100_000_000),
                         {"CPP20": 12, "RUST2024": 13})
        self.assertEqual([result["scaling"][k] for k in ("groups", "pairs", "stable_order")], [16, 36, 34])
        data = deepcopy(self.data)
        for r in data["rows"]:
            r["cpu_ns"], r["wall_ns"] = 2, 3
            r["v14"]["cpu_ns"] = 1
        with self.assertRaises(ValueError):
            study.validate(data)
        data["rows_sha256"] = m.fingerprint(data["rows"])
        altered = study.score(data)
        self.assertEqual(altered["all"]["cpu_v15_over_v14"]["ratio"], 2)
        for k in ("median_pct", "p95_pct", "within_30pct", "within_30pct_or_10ms"):
            self.assertEqual(altered["all"][k], result["all"][k])
        self.assertEqual(altered["scaling"], result["scaling"])


class Scaling(TestCase):
    def test_only_consecutive_variants_on_the_same_elf_and_boot(self):
        def row(panel, binary, variant, t):
            return dict(panel=panel, binary_sha256=binary, variant=variant, gce_samples_ns=[t] * 7)

        rows = [row("a", "x", 2, 20), row("a", "x", 1, 10), row("a", "x", 3, 5),
                row("b", "x", 1, 40), row("b", "x", 2, 40),
                row("a", "y", 1, 10), row("a", "y", 2, 20)]
        # 30% is inclusive. A predicted tie misses a separated order.
        result = study.scaling(rows, [26, 10, 26, 20, 20, 10, 20])
        self.assertEqual(result, dict(groups=3, pairs=4, median_ratio_error_pct=15.0,
                                      ratio_within_30pct=3, stable_order=3, correct_order=2))
        with self.assertRaises(ValueError):
            study.scaling(rows, [1])

    def test_identical_inputs_fail_even_when_the_case_name_changes(self):
        prior = dict(case="old", panel="long", problem="p", language="CPP20", binary_sha256="elf",
                     source_sha256="src", input_sha256="shared", request_sha256="first")
        row = dict(prior, case="new", request_sha256="second", variant=1, expected_sha256="stdout",
                   gce_samples_ns=[100] * 7)
        with patch.object(study, "REFERENCE", m.fingerprint([row])), \
                patch.object(m, "training", return_value=(None, [prior])), \
                self.assertRaisesRegex(ValueError, "reused input_sha256"):
            study.check_reference([row])
