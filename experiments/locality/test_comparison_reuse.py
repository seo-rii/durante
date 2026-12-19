"""Check sampled page reuse and independent pressure and delay receipts."""
from collections import defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import comparison_reuse as study
from experiments.locality.test_fixtures import activity_v2


# Two consecutive far moves, new cold subset, old and new delays, old and new pressures.
EXPECTED = {
    "same": (0, 0, 0, 0, 924225, 924225),
    "near": (0, 0, 0, 0, 924225, 924225),
    "boundary": (743, 0, 0, 0, 2350785, 928065),
    "distant": (743, 0, 0, 0, 2350785, 928065),
    "four": (1699, 1, 0, 0, 4186305, 931905),
    "five": (1964, 2, 34311, 170, 4695105, 943425),
    "five-split": (1964, 2, 170, 170, 4695105, 943425),
    "eight": (2291, 5, 157522, 853, 5322945, 949185),
    "eight-split": (2291, 5, 853, 853, 5322945, 949185),
    "full": (2927, 1516, 163960, 161830, 6544065, 3834945),
}


def synthetic():
    native = study.model.native
    rows = []
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        ns = 200 if name == "full" else 100
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns)
        if arm != "native":
            _, _, prior_delay, delay, before, current = EXPECTED[name]
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=12294, branch_pairs=7072,
                                   addresses=5219, regions=64, pressure_x128=before if arm == "before" else current,
                                   **activity_v2(load_delay_x4=prior_delay if arm == "before" else delay))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class ComparisonReuse(TestCase):
    def test_equal_work_and_answer_across_page_spacings(self):
        cases = list(study.cases())
        self.assertEqual(study.model.fingerprint(cases),
                         "c875b3bb900c3bb627791e4b44f3b38737885116872f0c653ba5a66400449fda")
        self.assertEqual({(s["visits"], s["instructions"]) for s in cases}, {(4194304, 50334487)})
        self.assertEqual({s["expected_sha256"] for s in cases}, {study.benchmark.sha(pack("<Q", 4194304))})
        self.assertEqual(len({s["input_sha256"] for s in cases}), len(EXPECTED))
        for spec in cases:
            data = study.stdin(spec["case"])
            self.assertEqual(study.benchmark.sha(data), spec["input_sha256"])
            keys = unpack("<65536I", data)
            cycle = tuple(range(0, 4096 * spec["pages"] * spec["step_pages"], 4096 * spec["step_pages"]))
            self.assertLess(max(keys), 512 * 4096)
            self.assertEqual(keys, (cycle * (1 + len(keys) // len(cycle)))[:len(keys)])

    def test_pair_requires_two_far_moves_and_only_the_last_page_to_be_cold(self):
        self.assertEqual(study.waits([0, 7, 15, 22, 30]), (0, 0, 0))
        self.assertEqual(study.waits([0, 8, 0, 8, 16]), (3, 1, 0))
        self.assertEqual(study.waits([0, 128, 0, 128]), (2, 0, 0))
        for distance, delay in ((127, 0), (128, 85), (255, 85), (256, 256)):
            self.assertEqual(study.waits([0, 8, 8 + distance]), (1, 1, delay))

    def test_four_ways_per_set_and_displaced_page(self):
        # Touch page zero before introducing the fifth page. The oldest
        # page is now 64. Use the same sequence across five separate sets.
        order = [0, 1, 2, 3, 0, 4, 1]
        self.assertEqual(study.waits((i * 64 for i in order), previous=True), (5, 4, 341))
        self.assertEqual(study.waits(i * 64 for i in order), (5, 3, 256))
        self.assertEqual(study.waits(i * 65 for i in order), (5, 3, 256))

    def test_sample_edges_and_unsampled_exits(self):
        first = 12 + 5 * 512 + 2
        last = first + 12 * 65535
        with mock.patch.object(study, "sample_positions", return_value=[0, *range(first, first + 12), last, last + 7]):
            counts, base, probes = study.samples.__wrapped__()
        self.assertEqual(counts, dict(blocks=15, addresses=6, regions=2, branch_pairs=6))
        self.assertEqual((base, probes), (1128, (0, 0, 0, 65535)))
        for position in (5, first - 1, last + 8, last + 12, 50334487 - 1):
            with mock.patch.object(study, "sample_positions", return_value=[0, position]):
                with self.assertRaisesRegex(ValueError, "unexpected setup or exit"):
                    study.samples.__wrapped__()

    def test_six_orders_and_fixed_pressures(self):
        data = synthetic()
        schedule = defaultdict(list)
        for row in data["rows"]:
            schedule[row["case"]].append(row["variant"])
        for order in schedule.values():
            self.assertCountEqual(zip(*[iter(order)] * 3, strict=True), permutations(("native", "before", "current")))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 10, 180))
        for row in result["cases"]:
            self.assertEqual((row["probe_samples"], row["base_pressure_x128"]), (3083, 924225))
            self.assertEqual((row["far_pairs"], row["cold_pairs"], row["before_load_delay_x4"],
                              row["load_delay_x4"], row["before_pressure_x128"], row["current_pressure_x128"]), EXPECTED[row["case"]])
        ratios = {r["case"]: r["over_same"] for r in result["comparisons"]}
        self.assertEqual(ratios["full"]["native"], 2)
        self.assertEqual(ratios["near"], dict(native=1, before=1, current=1))
        self.assertGreater(ratios["distant"]["current"], 1)
        self.assertLess(ratios["distant"]["current"], ratios["distant"]["before"])
        for name in ("five", "eight"):
            self.assertGreater(ratios[name]["before"], ratios[name + "-split"]["before"])
            self.assertEqual(ratios[name]["current"], ratios[name + "-split"]["current"])
        hits = {r["case"]: r["early_hits"] for r in result["cases"]}
        self.assertEqual(hits["boundary"], 2)
        self.assertEqual(hits["five-split"], 8)
        self.assertEqual(hits["full"], 0)

    def test_reject_incomplete_schedule_or_consistent_counter_errors(self):
        data = synthetic()
        with self.assertRaisesRegex(ValueError, "different loop experiment"):
            study.score(dict(data, meta=dict(data["meta"], binary_sha256=None)))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        keys = ("blocks", "addresses", "regions", "branch_pairs", "changes", "pressure_x128", "load_delay_x4")
        for arm, key in product(("before", "current"), keys):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["variant"] == arm and row["case"] == "five":
                    row["activity"][key] += 1
            with self.subTest(arm=arm, key=key), self.assertRaises(ValueError):
                study.score(changed)
