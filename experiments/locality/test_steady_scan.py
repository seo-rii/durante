"""Check paired scan inputs, branch histories and six-order synthetic receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import iter_unpack, pack
from unittest import TestCase, mock

from experiments.locality import steady_scan as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    specs = list(study.cases())
    targets = {s["case"]: study.samples(s) for s in specs}
    for spec, arm in study.stream.crossover(specs):
        name = spec["case"]
        reps[name, arm] += 1
        cost = 300 if name.endswith("-random") else 200 if name.endswith("-taken") else 100
        ns = reps[name, arm] * cost
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=500000, **targets[name],
                                   **activity_v2(periodic_changes=3 if arm == "before" else 7))
        rows.append(row)
    return dict(meta=study.identity(), cpu=4, model="synthetic", kernel="test", rows=rows)


class SteadyScan(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_same_signed_words_and_checksums_at_both_strides(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "f13dc9f8ae12cab5703ac4de1629d9b198c9e9bfedb6e0029084402bc1529990")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 6)
        counts = dict(fallthrough=0, taken=32768, biased=31744, balanced=16384)
        for spec in specs:
            stride, order = spec["stride"], spec["order"]
            self.assertEqual((spec["visits"], spec["instructions"]), (16777216, 100994070))
            raw, flags, answer = study.fixture(stride, order)
            words = [w for w, in iter_unpack(f"<i{stride-4}x", raw)]
            self.assertEqual(bytes(w < 0 for w in words), flags)
            self.assertEqual(flags, study.fixture(4, order)[1])
            self.assertEqual(flags.count(1), counts[order.split("-")[0]])
            self.assertEqual(spec["taken"], 512 * flags.count(1))
            period = (flags + flags).find(flags, 1)
            self.assertEqual(period, {"biased-runs": 8192, "balanced-runs": 512}.get(
                order, 32768 if order.endswith("-random") else 1))
            sums = [512 * sum(w & 0xffffffff for w in words[255::256] if (w < 0) == sign) for sign in (0, 1)]
            self.assertEqual(study.benchmark.sha(pack("<QQ", *sums)), answer)

    def test_group_and_pass_boundaries_and_distinct_latches(self):
        wrap = 14 + 197254
        end = 10 + 512 * 197254
        targets = [13, 14, 16, 17, 19, 1544, 1549, 1550, 1551, 1552, 1554, 1555, 1558,
                   wrap - 9, wrap - 7, wrap - 6, wrap - 5, wrap - 4, wrap, end - 1, end]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            plan = study.sample_plan.__wrapped__()
        self.assertEqual(plan, (21, [0, 0, 255, 256, 0], [0, 0, 255, 256],
                                [True, True, False, False], [True, True, False]))
        with mock.patch.object(study, "sample_plan", return_value=plan):
            for order, pairs, changes in (("balanced-runs", 11, 5), ("fallthrough", 12, 4)):
                self.assertEqual(study.samples(dict(stride=32, order=order)),
                                 dict(blocks=21, addresses=5, regions=3, branch_pairs=pairs, changes=changes))

    def test_crossover_native_medians_and_raw_changes(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual([p["ratios"]["native"] for p in result["comparisons"]], [2, 3, 3] * 2)
        for row in result["cases"]:
            self.assertEqual((row["blocks"], row["addresses"], row["regions"]), (24655, 12321, row["stride"] * 8))
            self.assertEqual(row["before_ns"], row["changes"] - 3)
            self.assertEqual(row["current_ns"], row["changes"] - 7)

    def test_reject_changed_pins_schedule_or_repeated_bad_samples(self):
        for field in ("source_sha256", "binaries_sha256", "cases_sha256", "before", "current"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        rows = self.data["rows"]
        for altered in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=altered))
        for arm, field in (("before", "instructions"), ("before", "changes"), ("current", "branch_pairs"),
                           ("current", "addresses"), ("before", "regions"), ("current", "load_delay_x4")):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "s4-taken" and row["variant"] == arm:
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
