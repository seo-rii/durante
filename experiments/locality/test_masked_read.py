"""Check the masked SIMD read experiment without instrumenting a guest."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import masked_read as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        permuted = spec["order"] == "permuted"
        retained = spec["index"] == "retained"
        ns = 100 * repeats[name, arm] * (3 if permuted else 1) * (1 if retained else 2)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=500_000,
                                   **study.sample_plan()[0])
            if arm == "current":
                row["activity"].update(activity_v2(),
                                       **study.region_counts(spec["active_bytes"], spec["order"]),
                                       pressure_x128=1_500_000 if permuted else 500_000)
        rows.append(row)
    return dict(meta=study.identity(), cpu=3, model="synthetic", kernel="test", rows=rows)


class MaskedRead(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_equal_work_and_matched_output(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "6022bdf195c67e83f3637322ad93663598f8aba53d1e2e2b99bf64d54c178965")
        self.assertEqual({(s["instructions"], s["visits"]) for s in specs}, {(73_400_373, 2_097_152)})
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual(list(Counter(s["expected_sha256"] for s in specs).values()), [2] * 6)
        for s in specs:
            raw = pack("<III", s["active_bytes"], s["order"] == "permuted", s["index"] == "overwritten")
            self.assertEqual(study.benchmark.sha(raw), s["input_sha256"])

    def test_generator_permutation_and_bounds(self):
        # Undo the xorshift (an involution on 21 bits) and odd multiply.
        n = study.VISITS
        inverse = pow(0x9e3779b1, -1, n)
        for i in (0, n - 1, study.PROBE, *study.sample_plan()[1]):
            y = study.slot(i, 16 * n, "permuted")
            for size in study.FOOTPRINTS:
                offset = 16 * y & (size - 16)
                self.assertLessEqual(offset + 16, size)
                self.assertEqual(offset, 16 * study.slot(i, size, "permuted"))
                self.assertEqual(16 * i % size, 16 * study.slot(i, size, "sequential"))
            for _ in range(3):
                y = (y ^ (y >> 11)) * inverse % n
            self.assertEqual(y, i)

    def test_output_from_sign_bits_and_order_probe(self):
        # Compute the mask directly over one period. Only bits 7 and
        # 15 vary. The index at visit 1,234,567 also checks the order.
        for size in study.FOOTPRINTS:
            slots = size // 16
            period = min(65536, slots)
            masks = sum(8 + (i >> 7 & 1) + (i >> 14 & 2) for i in range(period))
            for order, key in zip(study.ORDERS, (1_234_567, 1_212_629), strict=True):
                values, total, probe = unpack("<3Q", study.output(size, order))
                self.assertEqual(values, (2**32 + slots - 1) * (study.VISITS // 2))
                self.assertEqual(total, masks * (study.VISITS // period))
                self.assertEqual(probe, 2**31 + key % slots)

    def test_raw_visits_and_true_sample_spacing(self):
        fixed, visits = study.sample_plan()
        self.assertEqual(fixed, dict(blocks=17914, branch_pairs=17910, changes=0))
        self.assertEqual(len(visits), 11271)
        self.assertEqual(study.geometry(1 << 25, "sequential"), dict(sampled_pages=7407, median_sample_gap_bytes=2288))
        self.assertEqual(study.geometry(1 << 25, "permuted"), dict(sampled_pages=6144, median_sample_gap_bytes=9717112))
        start = study.START
        with mock.patch.object(study, "sample_positions", return_value=(start, start + 21, start + 22, start + 30)):
            self.assertEqual(study.sample_plan.__wrapped__()[1], (0, 0, 1))

    def test_writes_and_first_reads_have_distinct_costs(self):
        expected = [(4, 49), (4, 49), (512, 114), (512, 114), (7407, 1740), (7159, 1452)]
        for (size, order), (regions, evictions) in zip(
                ((n, o) for n in study.FOOTPRINTS for o in study.ORDERS), expected, strict=True):
            self.assertEqual(study.region_counts(size, order),
                             dict(addresses=11271, regions=regions, write_evictions=evictions))

    def test_crossover_and_paired_ratios(self):
        arms = defaultdict(list)
        for row in self.data["rows"]:
            arms[row["case"]].append(row["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"], result["sampled_reads"]), (12, 216, 11271))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(result["comparisons"][0]["permuted_over_sequential"], dict(native=3, before=1, current=3))
        self.assertEqual(result["matched"][1]["overwritten_over_retained"], dict(native=2, before=1, current=1))

    def test_reject_altered_receipts_schedule_and_impossible_counts(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for key in ("instructions", "stos_entries", "blocks", "branch_pairs", "changes", "addresses",
                    "divides", "write_evictions", "regions"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["variant"] == "current" and row["case"].endswith("-overwritten"):
                    target = row if key in row else row["activity"]
                    target[key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
