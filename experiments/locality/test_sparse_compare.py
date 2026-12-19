"""Check the matched comparison guests, sample addresses and crossover receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import sparse_compare as study
from experiments.locality.test_fixtures import activity_v2


# Cold sampled pages, distant insertions and replay of the three direct
# table bands, with separate results for sorted and mixed branch outcomes.
PRIOR = {
    "near": ((4, 0, 0), (4, 0, 0)),
    "split": ((4, 1, 512), (4, 0, 0)),
    "middle": ((256, 63, 8064), (256, 53, 6784)),
    "scan": ((7866, 123, 40064), (7939, 20, 10240)),
    "stride": ((7737, 7733, 2027392), (7725, 5219, 1239552)),
    "random": ((7696, 7191, 2891648), (7713, 7195, 2865920)),
}

TARGETS = dict(
    PRIOR,
    scan=((7855, 122, 39552), (7934, 20, 10240)),
    stride=((7729, 7725, 2025216), (7711, 5207, 1236864)),
    random=((7688, 7184, 2888832), (7704, 7188, 2863232)),
)


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        direct = spec["form"] == "direct"
        reps[name, arm] += 1
        ns = 100 * reps[name, arm] * (3 if spec["profile"] == "random" else 1) * (1 if direct else 2)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            changes = 63 if spec["order"] == "sorted" else 4068
            keyed = direct or arm == "current"
            targets = PRIOR if arm == "before" else TARGETS
            delay = targets[spec["profile"]][study.ORDERS.index(spec["order"])][2] if keyed else 0
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=20859, branch_pairs=16792,
                                   addresses=8597 if keyed else 385, regions=256, indirect=8212, changes=changes,
                                   pressure_x128=500000, **activity_v2(periodic_changes=2, load_delay_x4=delay))
        rows.append(row)
    return dict(meta=study.identity(), cpu=4, model="synthetic", kernel="test", rows=rows)


class SparseCompare(TestCase):
    def test_fixed_flags_equal_multiplicities_and_weighted_output(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "c623562775d0e995f3c81f1db8cf4739359b9f3ce65f37a6cbfc91944bb2cfbc")
        self.assertEqual(Counter(Counter(s["input_sha256"] for s in specs).values()), {2: 12})
        self.assertEqual({s["instructions"] for s in specs}, {85459099})
        self.assertEqual({s["visits"] for s in specs}, {8388608})
        for order in study.ORDERS:
            flags, answer = study.flags(order)
            self.assertEqual(Counter(flags), {0: 131072, 1: 131072})
            shift = 262144 * sum(range(32))
            sums = [sum(32 * i + shift for i, f in enumerate(flags) if f == bit) for bit in (0, 1)]
            self.assertEqual(answer, study.benchmark.sha(pack("<QQ", *sums)))
            for profile, count in study.LINES.items():
                data = study.stdin(profile, order)
                self.assertEqual(len(data), 1048576)
                entries = unpack("<262144I", data)
                visits = Counter(entries)
                self.assertEqual((len(visits), set(visits.values())), (count, {262144 // count}))
                self.assertTrue(all(n < 16777216 and n % 64 == 0 for n in visits))
                self.assertEqual(bytes(n // 64 % 2 for n in entries), flags)
                if profile == "split":
                    near = unpack("<262144I", study.stdin("near", order))
                    self.assertEqual(entries, tuple(n + (8388608 if n >= 8192 else 0) for n in near))

    def test_layout_only_changes_one_load_operand(self):
        direct = bytes.fromhex("48 8d 7e 04 8b 46 00 f6 04 03 01 75 05")
        calculated = bytes.fromhex("48 8d 7e 04 8b 47 fc f6 04 03 01 75 05")
        study.check_layout(direct, calculated)
        for left, right in ((direct, direct), (direct * 2, calculated * 2), (direct, calculated[:-1] + b"\x06")):
            with self.assertRaisesRegex(ValueError, "layout"):
                study.check_layout(left, right)

    def test_sample_positions_and_target_reuse(self):
        for profile, results in TARGETS.items():
            for order, changes, (cold, jumps, delay) in zip(study.ORDERS, (63, 4068), results, strict=True):
                raw, history = study.samples(profile, order)
                previous, prior = study.samples(profile, order, previous=True)
                self.assertEqual(raw, previous)
                self.assertEqual((prior["cold_targets"], prior["distant_targets"], prior["direct_table_delay_x4"]),
                                 PRIOR[profile][study.ORDERS.index(order)])
                self.assertEqual(raw, dict(blocks=20859, branch_pairs=16792, changes=changes, indirect=8212))
                self.assertEqual(history, dict(fill_reads=385, fill_regions=256, index_regions=256,
                                               cold_targets=cold, distant_targets=jumps, direct_table_delay_x4=delay))

    def test_first_and_last_instructions_of_blocks(self):
        start = 10 + 6 * 262144 + 5
        end, stop = start + 2621444, 85459099 - 12
        positions = [0, 9, 10, 15, 16, start - 6, start - 5, start - 1, start, start + 1, start + 2,
                     start + 5, start + 6, start + 7, start + 8, start + 11, start + 12,
                     end - 12, end - 3, end - 2, end - 1, end + 2, stop - 1, stop]
        with mock.patch.object(study, "sample_positions", return_value=positions):
            raw, history = study.samples.__wrapped__("scan", "sorted")
        self.assertEqual(raw, dict(blocks=24, branch_pairs=11, changes=5, indirect=5))
        self.assertEqual(history, dict(fill_reads=4, fill_regions=2, index_regions=2, cold_targets=2,
                                       distant_targets=0, direct_table_delay_x4=0))

    def test_crossover_orders_and_independent_delay_measurements(self):
        with mock.patch.multiple(study.model, NEW_SOURCE=study.BEFORE[0], NEW_CLIENT=study.BEFORE[1]), \
                self.assertRaisesRegex(ValueError, "two distinct clients"):
            study.capture(None, None, {})
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: 1 + work["load_delay_x4"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 24, 432))
        for row in result["cases"]:
            direct = row["form"] == "direct"
            delay = row["direct_table_delay_x4"]
            prior = PRIOR[row["profile"]][study.ORDERS.index(row["order"])][2]
            self.assertEqual(row["before_ns"], 1 + (prior if direct else 0))
            self.assertEqual(row["current_ns"], 1 + delay)
            self.assertEqual(row["current_addresses"], 8597)
            self.assertEqual(row["before_addresses"], 8597 if direct else 385)
        self.assertEqual((len(result["matched"]), len(result["comparisons"])), (12, 4))
        for item in result["matched"]:
            delay = PRIOR[item["profile"]][study.ORDERS.index(item["order"])][2]
            self.assertEqual(item["calculated_over_direct"], dict(native=2, before=1 / (1 + delay), current=1))
        for item in result["comparisons"]:
            j = study.ORDERS.index(item["order"])
            ratio = (1 + TARGETS["random"][j][2]) / (1 + TARGETS["scan"][j][2])
            old_ratio = (1 + PRIOR["random"][j][2]) / (1 + PRIOR["scan"][j][2])
            prior = old_ratio if item["form"] == "direct" else 1
            self.assertEqual(item["random_over_scan"], dict(native=3, before=prior, current=ratio))

    def test_reject_changed_identity_or_consistent_wrong_counts(self):
        data = synthetic()
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: None})))
        rows = data["rows"]
        for wrong in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=wrong))
        for key in ("instructions", "branch_pairs", "changes", "blocks", "regions", "addresses",
                    "indirect", "load_delay_x4", "pressure_x128"):
            edited = deepcopy(data)
            for row in edited["rows"]:
                if row["case"] == "calculated-random-mixed" and row["variant"] == "current":
                    target = row if key in row else row["activity"]
                    target[key] += 1
            with self.subTest(field=key), self.assertRaises(ValueError):
                study.score(edited)
        edited = deepcopy(data)
        for row in edited["rows"]:
            if "random-mixed" in row["case"] and row["variant"] == "current":
                row["activity"]["load_delay_x4"] -= 1
        with self.assertRaisesRegex(ValueError, "unexpected comparison samples"):
            study.score(edited)
        next(r for r in rows if r["variant"] == "before")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
