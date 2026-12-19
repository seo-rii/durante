"""Check the packed branch inputs and synthetic crossover without guest timings."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import branch_reuse as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repetitions = [], Counter()
    specs = list(study.cases())
    counts = {s["case"]: study.samples(s) for s in specs}
    for spec, arm in study.stream.crossover(specs):
        name = spec["case"]
        repetitions[name, arm] += 1
        ns = repetitions[name, arm] * 100 * {"fixed": 1, "flip": 2, "random": 6}[spec["order"]]
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=500000,
                                   **counts[name])
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=31))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class BranchReuse(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_one_elf_equal_work_and_balanced_decisions(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "5214c10a01a4d00cba5db96ecd90533e07b7982caf246a34c3453f822a26bed7")
        self.assertEqual(len({s["case"] for s in specs}), 20)
        self.assertEqual(len({s["input_sha256"] for s in specs}), 20)
        tables, random = {}, set()
        for spec in specs:
            span, order = spec["span"], spec["order"]
            self.assertEqual((spec["instructions"], spec["visits"], spec["taken"]),
                             (85459355, 8388608, 4194304))
            data, decisions = study.fixture(span, order)
            self.assertEqual(len(data), 102400)
            self.assertEqual(study.benchmark.sha(data), spec["input_sha256"])
            self.assertEqual(data[:4096], pack("<I4092x", span - 1))
            table, masks = data[4096:-32768], data[-32768:]
            self.assertEqual(table, tables.setdefault(span, table))
            self.assertEqual(table[span:], bytes(65536 - span))
            decoded = bytes(bool(table[i & (span - 1)] & (masks[i // 4] >> (2 * (i % 4))))
                            for i in range(131072))
            self.assertEqual(decoded, decisions)
            self.assertEqual(decoded.count(1), 65536)
            if order == "fixed":
                self.assertEqual(decoded, decoded[:span] * (131072 // span))
            elif order == "flip":
                self.assertEqual(decoded[span:], bytes(1 - b for b in decoded[:-span]))
            else:
                random.add(decoded)
            right = sum(64 * i + 131072 * 2016 for i, b in enumerate(decoded, 1) if b)
            total = 8388608 * 8388609 // 2
            self.assertEqual(study.benchmark.sha(pack("<QQ", total - right, right)), spec["expected_sha256"])
            flips = decoded.count(b"\0\1") + decoded.count(b"\1\0")
            self.assertEqual(spec["transitions"], 64 * flips + 63 * (decoded[-1] != decoded[0]))
        self.assertEqual(len(random), 1)

    def test_single_address_control_and_repeat_samples(self):
        specs = {s["case"]: s for s in study.cases()}
        self.assertNotIn("1-fixed", specs)
        self.assertEqual(specs["1-flip"]["transitions"], 8388607)
        self.assertTrue(4_000_000 < specs["1-random"]["transitions"] < 4_400_000)
        for order, changed in (("flip", 2038), ("random", 2064)):
            self.assertEqual(study.reuse(specs["1-" + order]),
                             dict(sampled_tests=4116, revisits=4115, changed_on_revisit=changed))
        for spec in specs.values():
            samples, reuse = study.samples(spec), study.reuse(spec)
            self.assertEqual((samples["blocks"], samples["branch_pairs"], samples["addresses"]),
                             (20859, 16452, 4394))
            self.assertEqual(samples["regions"], 8 + max(1, spec["span"] // 4096))
            self.assertEqual(reuse["changed_on_revisit"] == 0, spec["order"] == "fixed")
            if spec["order"] == "random":
                self.assertEqual(samples["changes"], 2816)

    def test_six_orders_and_same_span_ratios(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", return_value=100):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (20, 360))
        self.assertEqual(result["cases"][0]["native_ns"], 700)
        self.assertEqual(len(result["comparisons"]), 7)
        self.assertNotIn("random_over_fixed", result["comparisons"][0])
        self.assertEqual(result["median_ratios"]["random_over_fixed"], dict(native=6, before=1, current=1))
        self.assertEqual(result["median_ratios"]["random_over_flip"], dict(native=3, before=1, current=1))

    def test_check_raw_changes_and_price_only_undiscounted_events(self):
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda inputs, _: inputs["changes"]):
            result = study.score(self.data)
        for case in result["cases"]:
            self.assertEqual(case["before_ns"], case["changes"])
            self.assertEqual(case["current_ns"], case["changes"] - 31)
            self.assertEqual(case["periodic_changes"], 31)
        for key in ("addresses", "branch_pairs", "changes", "regions", "divides"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["variant"] == "current":
                    row["activity"][key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)

    def test_reject_changed_receipts_or_schedule(self):
        for arm, key, value in (("meta", "before", ""), ("meta", "current_source", ""),
                                ("meta", "source_sha256", ""), ("meta", "binary_sha256", ""),
                                ("meta", "cases_sha256", ""), ("native", "wall_ns", True),
                                ("current", "instructions", 1), ("before", "movs_entries", 1),
                                ("before", "variant", "current")):
            data = deepcopy(self.data)
            row = data["meta"] if arm == "meta" else next(r for r in data["rows"] if r["variant"] == arm)
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
        data = deepcopy(self.data)
        data["rows"].pop()
        with self.assertRaises(ValueError):
            study.score(data)
        data = deepcopy(self.data)
        next(r for r in data["rows"] if r["variant"] == "before")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
