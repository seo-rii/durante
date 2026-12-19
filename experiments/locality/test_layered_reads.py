"""Validate the shared-base controls using independent checks and synthetic counters."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import pack
from unittest import TestCase, mock

from experiments.locality import layered_reads as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        layered = spec["layout"] == "layered"
        shuffled = spec["order"] == "random"
        ns = 100 * repeats[name, arm] * (2 if layered else 1) * (3 if shuffled else 1)
        ns *= (5 if spec["slot_step"] == -16 else 1) * (7 if spec["words"] == max(study.WORDS) else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, regions=1,
                                   pressure_x128=500_000, **study.plan()[0])
            if arm == "current":
                delay = study.delay(spec["layout"], spec["words"], spec["order"])
                row["activity"].update(activity_v2(load_delay_x4=delay, write_evictions=1360),
                                       pressure_x128=750_000 if shuffled else 500_000)
        rows.append(row)
    return dict(meta=study.identity(), cpu=7, model="synthetic", kernel="test", rows=rows)


class LayeredReads(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_registration_inputs_and_native_checksums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "2aeb95f52de20a124d3dfaff3fe1577989770c51e1ec33250c5e7c251c7cbe4b")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 16)
        self.assertEqual({(s["instructions"], s["visits"]) for s in specs}, {(264_241_251, 8_388_608)})
        self.assertEqual({s["active_bytes"] for s in specs}, {32 << 10, 256 << 10, 8 << 20, 64 << 20})
        final = {(8192, "linear"): (4094, 8190), (8192, "random"): (3322, 6972),
                 (2097152, "linear"): (1048574, 2097150), (2097152, "random"): (66810, 1604604)}
        for spec in specs:
            words, order, step = spec["words"], spec["order"], spec["slot_step"]
            layered = spec["layout"] == "layered"
            raw = pack("<4I", words // 2 - 1, layered, step == -16, order == "random")
            self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
            slots = [128 + (d + 1) * step for d in range(8)]
            self.assertTrue(len(set(slots)) == 8 and min(slots) >= 0 and max(slots) <= 120)
            bases = [d * words if layered else 0 for d in range(8)]
            sums = [sum((2 * base + lane * words + words // 2 - 1) << 19 for base in bases)
                    for lane in range(2)]
            result = pack("<4Q", *sums, *(bases[-1] + v for v in final[words, order]))
            self.assertEqual(study.benchmark.sha(result), spec["expected_sha256"])

    def test_disjoint_permutations_at_each_depth(self):
        words, visits = 512, 2048
        for layout, order in product(study.LAYOUTS, study.ORDERS):
            pairs = [study.values(i, layout, words, order) for i in range(visits)]
            for d in range(8):
                left, right = zip(*pairs[d::8])
                start = d * words if layout == "layered" else 0
                self.assertEqual(sorted(left), list(range(start, start + 256)))
                self.assertEqual(sorted(right), list(range(start + 256, start + 512)))
            expected = pack("<4Q", *map(sum, zip(*pairs)), *pairs[-1])
            self.assertEqual(study.answer(layout, words, order, visits), expected)
        with self.assertRaises(ValueError):
            study.answer("shared", words, "linear", visits - 1)

    def test_only_pointer_slots_are_direct_reads(self):
        counters, positions = study.plan()
        self.assertEqual(counters, dict(blocks=64520, branch_pairs=21522, changes=0,
                                        addresses=16400, indirect=32800))
        self.assertEqual({i % 8 for _, i in positions}, set(range(8)))
        # The fill itself evicts 1,359 pending pages. The first slot
        # read displaces one more from set zero.
        self.assertEqual(study.region_counts(), dict(addresses=16400, regions=1, write_evictions=1360))
        for layout in study.LAYOUTS:
            for order, gap in zip(study.ORDERS, (12816, 1213200), strict=True):
                observed = study.geometry(layout, 1 << 21, order)
                self.assertEqual(observed["median_same_slot_gap_bytes"], gap)
                self.assertEqual(observed["sampled_pages"] > 2048, layout == "layered")
        start = study.START
        with mock.patch.object(study, "sample_positions", return_value=[0, 36, start + 20, start + 21, start + 57]):
            self.assertEqual(study.plan.__wrapped__()[1], ((4, 0), (5, 1)))

    def test_delay_requires_motion_of_the_base_and_a_large_offset(self):
        observed = {(layout, words, order): study.delay(layout, words, order)
                    for layout, words, order in product(study.LAYOUTS, study.WORDS, study.ORDERS)}
        expected = {("layered", 2_097_152, "linear"): 512,
                    ("layered", 2_097_152, "random"): 2_777_728}
        self.assertEqual(observed, {key: expected.get(key, 0) for key in observed})

    def test_six_orders_and_independent_contrasts(self):
        arms = defaultdict(list)
        for row in self.data["rows"]:
            arms[row["case"]].append(row["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"], result["cases"][0]["native_ns"]), (16, 288, 350))
        for group, field, native in (("comparisons", "random_over_linear", 3), ("layouts", "layered_over_shared", 2),
                                     ("steps", "step16_over_step8", 5), ("footprints", "large_over_small", 7)):
            self.assertEqual(len(result[group]), 8)
            for row in result[group]:
                self.assertEqual(row[field], dict(native=native, before=1, current=1.5 if native == 3 else 1))

    def test_reject_bad_schedule_identity_and_raw_counts(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for key in ("instructions", "movs_entries", "blocks", "addresses", "indirect",
                    "branch_pairs", "regions", "write_evictions", "load_delay_x4"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["variant"] == ("before" if key == "regions" else "current"):
                    target = row if key in row else row["activity"]
                    target[key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
