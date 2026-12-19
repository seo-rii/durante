"""Check the path layout, successor accounting and synthetic crossover schedule."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import branch_paths as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for s, arm in study.stream.crossover(study.cases()):
        name = s["case"]
        reps[name, arm] += 1
        ns = 100 * reps[name, arm] * (tuple(study.LAYOUTS).index(s["form"]) + 1)
        if s["form"] != "mask" and s["order"] == "random":
            ns *= 3
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(s))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=600_000,
                                   **study.samples(s["form"], s["order"]))
            if arm == "current":
                row["activity"].update(activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class BranchPaths(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_single_flag_stream_and_equal_work_pairs(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "45788a36c775d3fffcaa1c54ffbaeb3ad886ea90b82174c9ff5c92757c3bbe68")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 24)
        n = 131072
        for order in study.ORDERS:
            group = [s for s in specs if s["order"] == order]
            payload = study.stdin("fork", order)[4096:]
            self.assertEqual(Counter(payload), {0: n // 2, 1: n // 2})
            self.assertEqual(Counter(s["instructions"] for s in group),
                             {83_886_508: 2, 94_372_268: 2, 136_315_308: 2})
            shift = 6 * n * sum(range(80))
            sums = [sum(80 * (1 + 6 * i) + shift for i, flag in enumerate(payload) if flag == bit)
                    for bit in (0, 1)]
            for selector, spec in enumerate(group):
                raw = bytes([selector]) + bytes(4095) + payload
                self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
                self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<QQ", *sums)))
            if order == "sorted":
                self.assertEqual(group[0]["transitions"], 159)
            elif order == "bursts":
                self.assertEqual(payload, b"".join(bytes([b]) * 16 for b in payload[::16]))
            elif order == "periodic":
                self.assertEqual(payload, payload[:8] * (n // 8))

    def test_distinct_blocks_for_fallthrough_and_mask(self):
        controls = {"fork": (20474, 5011, 15323, 2505), "fall": (20474, 5011, 17888, 2505),
                    "sub": (23039, 7704, 18010, 3876), "bridge": (23039, 5117, 12825, 2556),
                    "long": (33282, 5074, 12697, 2597), "mask": (33282, 23076, 10204, 0)}
        for form, (blocks, addresses, pairs, changes) in controls.items():
            self.assertEqual(study.samples(form, "random"), dict(blocks=blocks, addresses=addresses,
                             regions=32, branch_pairs=pairs, changes=changes))
        for order in study.ORDERS:
            self.assertEqual(study.samples("mask", "random"), study.samples("mask", order))

    def test_six_orders_cpu_median_and_ratios(self):
        arms = defaultdict(list)
        for row in self.data["rows"]:
            arms[row["case"]].append(row["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", return_value=100):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (24, 432))
        self.assertEqual(result["cases"][0]["native_ns"], 1050)
        for comparison in result["comparisons"]:
            expected = 1 if comparison["form"] == "mask" else 3
            self.assertEqual(comparison["random_over_sorted"], dict(native=expected, before=1, current=1))
        self.assertEqual(result["matched"][0]["long_over_mask"]["native"], 2.5)
        self.assertEqual(result["matched"][1]["long_over_mask"]["native"], 5 / 6)

    def test_charge_only_nonperiodic_changes_but_check_raw_ones(self):
        data = deepcopy(self.data)
        for r in data["rows"]:
            if r["case"] == "fork-random" and r["variant"] == "current":
                r["activity"]["periodic_changes"] = 100
        result = study.score(data)["cases"][0]
        self.assertEqual((result["changes"], result["periodic_changes"]), (2505, 100))
        self.assertLess(result["current_ns"], result["before_ns"])
        for r in data["rows"]:
            if r["case"] == "fork-random" and r["variant"] == "current":
                r["activity"]["changes"] -= 100
        with self.assertRaisesRegex(ValueError, "unexpected path samples"):
            study.score(data)

    def test_reject_changed_receipts_schedule_work_and_control(self):
        for field in ("before", "current_source", "cases_sha256", "binary_sha256", "source_sha256"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        for field, value in (("cpu_ns", True), ("instructions", 1), ("movs_entries", 1), ("variant", "native")):
            data = deepcopy(self.data)
            next(r for r in data["rows"] if r["variant"] == "current")[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for field in ("pressure_x128", "addresses", "divides", "branch_pairs"):
            data = deepcopy(self.data)
            for r in data["rows"]:
                if r["case"] == "mask-sorted" and r["variant"] == "current":
                    r["activity"][field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
