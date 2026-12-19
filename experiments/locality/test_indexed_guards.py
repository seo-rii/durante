"""Decode the assembly inputs and check sampled work without running guests."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack_from
from unittest import TestCase, mock

from experiments.locality import indexed_guards as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows = []
    specs = list(study.cases())
    targets = {s["case"]: study.samples(s) for s in specs}
    for spec, arm in study.stream.crossover(specs):
        name = spec["case"]
        ns = {"same": 10, "indexed": 15, "changing": 30}[spec["order"]]
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=4_000_000,
                                   **targets[name], **activity_v2(periodic_changes=31 if arm == "before" else 57))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class IndexedGuards(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_same_address_sequence_and_balanced_register_guard(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "aa31edcfcd6a07c29badc34aa824b5c5cd5e1e6c5ce38c785fddd1f204fd44ce")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        tables = {}
        for spec in specs:
            span, order = spec["span"], spec["order"]
            raw, first, second = study.fixture(span, order)
            self.assertEqual(len(raw), 45056)
            self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
            self.assertEqual(tables.setdefault(span, raw[:-8192]), raw[:-8192])
            mask, = unpack_from("<I", raw)
            self.assertEqual(mask, span - 1)
            offsets = unpack_from(f"<{span}i", raw, 4096)
            self.assertEqual(sorted(offsets), list(range(span)))
            entries = unpack_from(f"<{span}I", raw, 4096 + 16384)
            values = [entries[offsets[i & mask]] for i in range(study.ROWS)]
            selectors = raw[-8192:]
            left = bytes(value >> 31 for value in values)
            right = bytes((value ^ (selectors[i // 8] >> (i % 8))) & 1 for i, value in enumerate(values))
            self.assertEqual((left, right), (first, second))
            if order == "same":
                self.assertEqual(left, right)
            else:
                self.assertEqual(sorted(Counter(zip(left, right)).values()), [study.ROWS // 4] * 4)
            if order == "changing":
                self.assertEqual(right[32768:], bytes(b ^ 1 for b in right[:32768]))
            else:
                self.assertEqual(right, right[:span] * (study.ROWS // span))
            # Every corresponding position contributes a 64-term arithmetic series.
            totals = [sum(64 * i + study.ROWS * 2016 for i, b in enumerate(bits, 1) if b == arm)
                      for bits in (left, right) for arm in (0, 1)]
            self.assertEqual(study.benchmark.sha(pack("<4Q", *totals)), spec["expected_sha256"])

    def test_sampled_guards_keep_the_first_outcome_and_vary_only_the_second(self):
        first = {}
        for spec in study.cases():
            self.assertEqual((spec["instructions"], spec["visits"], spec["taken_per_guard"]),
                             (71696736, 4194304, 2097152))
            samples = study.samples(spec)
            counts = study.guard_counts(spec)
            self.assertEqual((samples["blocks"], samples["branch_pairs"], samples["indirect"], samples["addresses"]),
                             (17496, 13320, 4136, 4206))
            self.assertEqual(samples["regions"], 2 + max(1, spec["span"] // 1024))
            self.assertEqual(counts["second_samples"], 3083)
            self.assertEqual(first.setdefault(spec["span"], counts["first_changes"]), counts["first_changes"])
            self.assertEqual(samples["changes"], 228 + counts["first_changes"] + counts["second_changes"])
            self.assertGreater(counts["revisits"], 0)
            self.assertEqual(counts["changed_on_revisit"] > 0, spec["order"] == "changing")
        self.assertEqual(first, {32: 2047, 256: 2067, 1024: 2082, 4096: 2074})

    def test_both_v2_arms_and_six_orders(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda inputs, _: inputs["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"], len(result["comparisons"])), (12, 216, 4))
        self.assertEqual(result["median_ratios"]["changing_over_same"]["native"], 3)
        self.assertEqual(result["median_ratios"]["changing_over_indexed"]["native"], 2)
        for row in result["cases"]:
            self.assertEqual(row["before_ns"], row["changes"] - 31)
            self.assertEqual(row["current_ns"], row["changes"] - 57)

    def test_reject_mismatched_sources_counts_or_schedule(self):
        for key in ("before_source", "before", "current", "cases_sha256", "binary_sha256", "source_sha256"):
            data = deepcopy(self.data)
            data["meta"][key] = ""
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
        for key in ("changes", "indirect", "addresses", "regions", "branch_pairs"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["variant"] == "current":
                    row["activity"][key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
        data = deepcopy(self.data)
        data["rows"].pop()
        with self.assertRaises(ValueError):
            study.score(data)
