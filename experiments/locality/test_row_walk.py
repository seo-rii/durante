"""Verify the row links, checksums, selected loads and synthetic receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack_from
from unittest import TestCase, mock

from experiments.locality import row_walk as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        factor = {"linear": 1, "shuffled": 6, "hot": 2}[spec["order"]]
        ns = reps[name, arm] * spec["width"] * factor * 100
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            delay = 100 * (factor - 1) if arm == "current" else 0
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=500_000,
                                   **activity_v2(load_delay_x4=delay), **study.plan(spec["form"])[0])
        rows.append(row)
    return dict(meta=study.identity(), cpu=6, model="synthetic", kernel="test", rows=rows)


class RowWalk(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_matched_work_and_order_sensitive_checksums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "0dc36d403048e58f3ad2db5a408d6f3692ececb4bde125bce60069ce3f8471da")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 3)
        self.assertEqual({s["instructions"] for s in specs}, {70_811_827})
        self.assertEqual({s["visits"] for s in specs}, {8_388_625})
        self.assertEqual({s["table_bytes"] for s in specs}, {8 << 20, 32 << 20})
        tables = {}
        for order in study.ORDERS:
            # Follow links from the actual serialized first row. Count
            # how many times each position occurs and how many later
            # prefixes include it, independently of the cycle formula.
            data = study.stdin("direct", 4, order)
            size = 64 if order == "hot" else 524288
            first = row = unpack_from("<I", data, 8)[0]
            seen = bytearray(524288)
            total = weighted = 0
            for i in range(size):
                if seen[row]:
                    self.fail("premature cycle")
                seen[row] = 1
                row = unpack_from("<I", data, 4096 + 4 * row)[0]
                copies = (8_388_625 - 1 - i) // size + 1
                total += copies * row
                weighted += row * (copies * (8_388_625 - i) - size * copies * (copies - 1) // 2)
                if i == 16:
                    final = row
                if i == 62 and order == "hot":
                    closing = 4096 + 4 * row
            self.assertEqual(row, first)
            output = pack("<QQQ", final, total, weighted % 2**64)
            tables[order] = data
            for spec in (s for s in specs if s["order"] == order):
                self.assertEqual(spec["active_rows"], size)
                payload = pack("<II", int(spec["form"] == "split"), spec["width"]) + data[8:]
                self.assertEqual(study.benchmark.sha(payload), spec["input_sha256"])
                self.assertEqual(study.benchmark.sha(output), spec["expected_sha256"])
        hot, full = tables["hot"], tables["shuffled"]
        self.assertEqual(hot[:closing], full[:closing])
        self.assertNotEqual(hot[closing:closing+4], full[closing:closing+4])
        self.assertEqual(hot[closing+4:], full[closing+4:])

    def test_hidden_row_reads_and_split_latch(self):
        specs = list(study.cases())
        self.assertEqual(study.plan("direct")[0], dict(blocks=17281, branch_pairs=17277, changes=0,
                                                       addresses=897, regions=512))
        self.assertEqual(study.plan("split")[0], dict(study.plan("direct")[0], branch_pairs=17276))
        self.assertEqual([s["row_samples"] for s in specs], [16375] * 6 + [10200] * 6)
        for spec in specs:
            if spec["order"] == "linear":
                self.assertEqual(spec["hops_64b"], spec["row_samples"] if spec["width"] == 16 else 0)
                self.assertEqual(spec["hops_4mib"], 0)
            else:
                self.assertGreater(spec["hops_4mib"], 0)
                if spec["order"] == "hot":
                    self.assertEqual(spec["sampled_row_pages"], 64)
                else:
                    self.assertGreater(spec["sampled_row_pages"], 2000)

    def test_six_orders_and_ratios(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: 100 + work["load_delay_x4"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 1400)
        self.assertEqual(len(result["comparisons"]), 4)
        for values in result["comparisons"]:
            self.assertEqual(values["shuffled_over_linear"], dict(native=6, before=1, current=6))
            self.assertEqual(values["shuffled_over_hot"], dict(native=3, before=1, current=3))
        self.assertEqual([w["wide_over_narrow"]["native"] for w in result["widths"]], [4] * 6)

    def test_reject_changed_identity_schedule_work_and_visibility(self):
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        rows = self.data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=changed))
        for arm, field in (("before", "instructions"), ("current", "movs_entries"), ("before", "load_delay_x4"),
                           ("before", "pressure_x128"), ("current", "addresses"), ("current", "branch_pairs"),
                           ("current", "changes"), ("before", "version"), ("current", "version")):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "direct-16-hot" and row["variant"] == arm:
                    if field == "version":
                        row["activity"] = dict({k: row["activity"][k] for k in study.model.native.ACTIVITY}, version=1)
                    else:
                        target = row if field in row else row["activity"]
                        target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
