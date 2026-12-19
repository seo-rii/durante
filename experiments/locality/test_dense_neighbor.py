"""Check scalar copies, neighboring reads and matched store comparisons."""
from collections import defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import iter_unpack, unpack
from unittest import TestCase, mock

from experiments.locality import dense_neighbor as study, revision
from experiments.locality.test_fixtures import activity_v2

# Four pages per row. The external seed contributes four additional read
# pages in a ring and takes the place of the unread last row in a full table.
# Columns are distinct read pages, destination pages, subsequent writes
# to those pages in other rows, and page matches with the preceding row.
COVERAGE = {
    ("previous", "ring"): (12, 8, 4088, 4092),
    ("previous", "full"): (4096, 4096, 0, 4092),
    ("lookup", "ring"): (4, 8, 4088, 0),
    ("lookup", "full"): (4, 4096, 0, 0),
}
COUNTS = dict(blocks=6163, branch_pairs=6157, changes=0, addresses=6147)


def synthetic():
    native = study.model.native
    rows = []
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=100, wall_ns=200)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            regions = COVERAGE[spec["source"], spec["layout"]][0]
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), regions=regions, **COUNTS, **activity_v2())
            base = 393765 if spec["operation"] == "copy" else 658086
            row["activity"]["pressure_x128"] = base + (6048 if spec["prep"] == "full" else 0)
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class DenseNeighbor(TestCase):
    def test_recent_dense_stores_cover_the_next_read_in_both_loops(self):
        captured = study.score(revision.read(study.ARCHIVE))
        self.assertEqual(len(captured["cases"]), 16)
        for row in captured["cases"]:
            with self.subTest(case=row["case"]):
                # Only the four seed pages require separate read insertions.
                self.assertEqual(row["current_regions"], 4)
                self.assertEqual(row["current_pressure_x128"],
                                 row["before_pressure_x128"] + row["allocation_pressure_x128"])

    def test_submask_oracle_against_literal_row_updates(self):
        row = [((i + 1) * 0x9e3779b1) & 0xffffffff for i in range(65)]
        for depth in range(66):
            self.assertEqual([study.value(depth, i) for i in range(65)], row)
            row = [row[0]] + [a ^ b for a, b in zip(row, row[1:])]

    def test_single_schedule_and_trace_of_every_row(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "1d9cbc1d43265de6da7336631d28cc315fd1ff97ab2292341f635318f2185fd6")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 8)
        self.assertEqual(len({(s["operation"], s["input_sha256"]) for s in specs}), 16)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 16)
        self.assertEqual({(s["instructions"], s["cells"], s["stored_bytes"]) for s in specs},
                         {(25_216_046, 1024 * 4095, 16 << 20)})
        seed = [((i + 1) * 0x9e3779b1) & 0xffffffff for i in range(4096)]
        for spec in specs:
            op, source, layout, prep = spec["operation"], spec["source"], spec["layout"], spec["prep"]
            self.assertEqual(spec["read_bytes"], {"copy": 4, "neighbor": 8}[op] * 1024 * 4095)
            data = study.stdin(source, layout, prep)
            mask, previous, stride = unpack("<III", data)
            self.assertEqual((mask, previous), (1 if layout == "ring" else 1023, int(source == "previous")))
            self.assertEqual(stride, 4096 if prep == "full" else 0)
            self.assertEqual(study.benchmark.sha(data), spec["input_sha256"])
            result = study.output(op, source, layout, prep)
            self.assertEqual(study.benchmark.sha(result), spec["expected_sha256"])
            trace = list(iter_unpack("<III", result[8:-16384]))
            self.assertEqual(unpack("<II", result[:8]), (stride, stride * 4096))
            self.assertEqual(len(trace), 1024)
            for row, (src, dst, _) in enumerate(trace):
                self.assertEqual(src, trace[row - 1][1] if previous and row else 16 << 20)
                self.assertEqual(dst, (row & mask) * 16384)
                self.assertNotEqual(src, dst)
            self.assertEqual(spec["destination_bytes"], len({dst for _, dst, _ in trace}) * 16384)
            self.assertEqual(spec["stores_before_read"], 4095 if previous else None)
            self.assertEqual(spec["stores_before_overwrite"], 8191 if mask == 1 else None)
            # For power-of-two depths all internal binomial coefficients are even.
            shift = 1024 if previous else 1
            bottom = unpack("<4096I", result[-16384:])
            if op == "copy":
                self.assertEqual(bottom, tuple(seed))
                self.assertEqual({edge for _, _, edge in trace}, {seed[-1]})
            else:
                self.assertEqual(bottom, tuple(a ^ b for a, b in zip(seed, [0] * shift + seed)))
            self.assertEqual(bottom[-1], trace[-1][2])

    def test_page_preparation_only_changes_the_header(self):
        payloads = {}
        for spec in study.cases():
            op, source, layout, prep = spec["operation"], spec["source"], spec["layout"], spec["prep"]
            result = study.output(op, source, layout, prep)
            self.assertEqual(payloads.setdefault((op, source, layout), result[8:]), result[8:])
            stride, distance = unpack("<II", result[:8])
            prepared = {i * stride // 4096 for i in range(4096)}
            destinations = {dst // 4096 + page for _, dst, _ in iter_unpack("<III", result[8:-16384])
                            for page in range(4)}
            self.assertEqual((stride, distance), (spec["page_stride"], 16 << 20 if prep == "full" else 0))
            self.assertEqual(len(prepared), spec["prepared_pages"])
            self.assertEqual(len(destinations - prepared), spec["unprepared_destination_pages"])

    def test_sample_boundaries_and_coverage(self):
        counts, samples, overhead = study.plan()
        self.assertEqual(counts, COUNTS)
        self.assertEqual(overhead, dict(same=357, full=6405))
        self.assertEqual((min(j for _, j in samples), max(j for _, j in samples)), (3, 4094))
        for spec in study.cases():
            read, store, reuse, readback = COVERAGE[spec["source"], spec["layout"]]
            self.assertEqual(study.coverage(spec["source"], spec["layout"]),
                             dict(read_pages=read, store_pages=store, store_page_reuses=reuse, readback_pages=readback))
        first = study.START + 7
        tail = study.START + study.SPAN - 12
        targets = [0, study.TOUCH_END - 5, study.TOUCH_END - 4, study.START - 10, study.START - 9, first - 1,
                   first, first + 5, tail - 6, tail - 1, tail, study.INSTRUCTIONS - 18]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            counts, visits, _ = study.plan.__wrapped__()
        self.assertEqual(counts, dict(blocks=12, branch_pairs=6, changes=4, addresses=4))
        self.assertEqual(visits, ((0, 1), (0, 1), (0, 4095), (0, 4095)))

    def test_compare_one_factor_and_distinguish_equal_estimates_from_equal_counts(self):
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
            if row["variant"] == "current" and row["case"] == "lookup-full-same":
                row["activity"]["load_delay_x4"] = 1
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3, strict=True), permutations(("before", "native", "current")))
        with mock.patch.object(study.model, "estimate_ns", return_value=100):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 16, 288))
        for row in result["cases"]:
            self.assertEqual(row["allocation_pressure_x128"], 2048 if row["layout"] == "ring" else 1048576)
        pairs = {(r["case"], r["reference"]): r for r in result["comparisons"]}
        expected = {(f"{s}-{layout}-full", f"{s}-{layout}-same") for s, layout in COVERAGE}
        for prep in ("full", "same"):
            expected.update((f"{s}-full-{prep}", f"{s}-ring-{prep}") for s in ("lookup", "previous"))
            expected.update((f"previous-{layout}-{prep}", f"lookup-{layout}-{prep}") for layout in ("ring", "full"))
        self.assertEqual(set(pairs), expected | {("copy-" + x, "copy-" + y) for x, y in expected})
        self.assertEqual(len(result["comparisons"]), 24)
        for (case, _), pair in pairs.items():
            self.assertEqual(pair["operation"], "copy" if case.startswith("copy-") else "neighbor")
        self.assertEqual(pairs["lookup-full-full", "lookup-ring-full"]["same_counters"],
                         dict(before=True, current=True))
        lookup = pairs["lookup-full-same", "lookup-ring-same"]
        self.assertEqual(lookup["same_counters"], dict(before=True, current=False))
        self.assertEqual(lookup["relative"], dict(native=1, before=1, current=1))
        self.assertEqual(pairs["copy-lookup-full-same", "copy-lookup-ring-same"]["same_counters"],
                         dict(before=True, current=True))

    def test_reject_missing_runs_and_stably_incorrect_counters(self):
        data = synthetic()
        for field in ("source_sha256", "binary_sha256"):
            altered = deepcopy(data)
            altered["meta"][field]["copy"] = altered["meta"][field]["neighbor"]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "different loop experiment"):
                study.score(altered)
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        fields = ("instructions", "blocks", "addresses", "branch_pairs", "changes")
        for arm, field in [*product(("before", "current"), fields), ("before", "regions"), ("before", "pressure_x128")]:
            bad = deepcopy(data)
            for row in bad["rows"]:
                if row["variant"] == arm and row["case"] == "copy-previous-ring-same":
                    target = row if field == "instructions" else row["activity"]
                    target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(bad)
