"""Regression checks for the process-local memory policy experiment."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from experiments.locality import page_policy as study


class PagePolicy(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = study.revision.read(study.ARCHIVE)
        cls.result = study.score(cls.data)

    def test_fixed_inputs_and_counters(self):
        self.assertEqual(study.model.fingerprint(self.data),
                         "860daabb67077db8ae5c829d8281027d8df3074fc108bba592e29e4601bd0833")
        for ext, digest in study.SOURCES.items():
            source = study.model.HERE / f"page_policy.{ext}"
            self.assertEqual(study.benchmark.sha(source.read_bytes()), digest)
        self.assertEqual(self.result["authority"], "diagnostic_only")
        self.assertEqual([self.result[k] for k in ("cases", "launches", "identical", "separated", "separated_ranges")],
                         [105, 1680, 105, 40, 29])
        for row in self.result["rows"]:
            self.assertEqual(len(row["estimates_ns"]), 4)
            self.assertEqual(len(set(row["estimates_ns"])), 1)
        row = next(r for r in self.result["rows"] if r["case"] == "clang/constant/64")
        self.assertEqual(row["medians_ns"], [12778000, 54656500])
        self.assertEqual(row["minor_faults"], [816, 16659])

    def test_balanced_schedule_and_independent_outputs(self):
        cases = {key: (data, output) for key, _, data, output in study.inputs()}
        self.assertEqual(len(cases), 105)
        order = Counter()
        plan = list(study.schedule())
        for a, b in zip(plan[::2], plan[1::2], strict=True):
            turn, name, arm, first = a
            self.assertEqual(b, (turn, name, arm, not first))
            order[name, arm, first] += 1
        for name, (data, output) in cases.items():
            for disabled in (False, True):
                self.assertEqual(order[name, "native", disabled], 3)
                self.assertEqual(order[name, "v15", disabled], 1)
            kind, n, *indices = map(int, data.split())
            self.assertEqual(len(indices), 64)
            initial = (0, -1, 1000000007, -1, 1000000007)[kind]
            table = {}
            total = 0
            for i in indices:
                index = i % n
                table[index] = table.get(index, initial) + 1
                total += table[index]
            if kind >= 3:
                total += initial * (n - len(table)) + sum(table.values())
            self.assertEqual(study.benchmark.sha(f"{total}\n".encode()), output)

    def test_closed_integer_intervals(self):
        for unit in (10, 1000, 10 * ((1 << 55) + 13)):
            self.assertFalse(study.disjoint(7 * unit, 13 * unit))
            self.assertTrue(study.disjoint(13 * unit + 1, 7 * unit))
        # Real-valued intervals intersect between 2 and 3, but no integer fits.
        self.assertTrue(study.disjoint(2, 3))
        self.assertTrue(study.disjoint(7, 13))

    def test_reject_ambiguous_rows_and_changed_contract(self):
        for index, key, value in ((0, "disabled", 1), (0, "turn", False), (0, "minor_faults", -1),
                                  (0, "cpu_ns", 1), (0, "case", "other"), (2, "arm", "native"),
                                  (2, "instructions", True), (2, "unexpected", 1)):
            with self.subTest(index=index, field=key), self.assertRaises(ValueError):
                rows = self.data["rows"].copy()
                rows[index] = dict(rows[index], **{key: value})
                study.score(dict(self.data, rows=rows))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, meta=dict(self.data["meta"], clock=1)))
        with self.assertRaises(ValueError):
            rows = deepcopy(self.data["rows"])
            del rows[2]["activity"]
            study.score(dict(self.data, rows=rows))

    def test_distinct_counters_do_not_prove_a_bound(self):
        rows = deepcopy(self.data["rows"])
        key = "clang/constant/64"
        changed = next(r for r in rows if r["case"] == key and r["arm"] == "v15")
        changed["instructions"] += 1
        result = study.score(dict(self.data, rows=rows))
        row = next(r for r in result["rows"] if r["case"] == key)
        self.assertFalse(row["identical"] or row["separated"] or row["separated_ranges"])

    def test_native_observations_never_modify_price(self):
        rows = deepcopy(self.data["rows"])
        for row in rows:
            if row["arm"] == "native":
                row.update(cpu_ns=3000, user_ns=2000, system_ns=1000, minor_faults=3)
        result = study.score(dict(self.data, rows=rows))
        self.assertEqual((result["separated"], result["separated_ranges"]), (0, 0))
        for a, b in zip(self.result["rows"], result["rows"], strict=True):
            self.assertEqual(a["estimates_ns"], b["estimates_ns"])
