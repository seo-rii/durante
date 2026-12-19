"""Verify the equal-width comparison controls without timing thresholds."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import compare_window as study
from experiments.locality.test_fixtures import activity_v2


# Dynamic instructions, samples, head samples, original branch pairs,
# and raw changes on the three flag orders.
COUNTS = {
    3: (94372272, 23039, 7763, 17919, (3786, 3850, 159)),
    7: (136315312, 33282, 17979, 28188, (8983, 8974, 159)),
    11: (178258352, 43528, 28304, 38453, (14118, 14156, 159)),
    12: (188744112, 46081, 30928, 40979, (15447, 15430, 159)),
    16: (230687152, 56325, 40936, 51191, (20493, 20420, 159)),
    24: (314573232, 76823, 61330, 71637, (30355, 30762, 159)),
}


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, order = spec["case"], spec["order"]
        direct = spec["form"] == "direct"
        repeats[name, arm] += 1
        ns = repeats[name, arm] * 100 * {"random": 5, "bursts": 2, "sorted": 1}[order] * (1 if direct else 3)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            _, blocks, heads, pairs, changes = COUNTS[spec["head"]]
            current = int(arm == "current")
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=blocks, branch_pairs=pairs - current,
                                   changes=changes[study.ORDERS.index(order)] - current,
                                   addresses=heads if direct else 0, regions=32 if direct else 0,
                                   pressure_x128=500000 + current, **activity_v2(periodic_changes=2 * current))
        rows.append(row)
    return dict(meta=study.identity(), cpu=0, model="synthetic", kernel="test", rows=rows)


class CompareWindow(TestCase):
    def test_same_flags_work_and_global_checksums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "8b917111f92477dd9577ca919b59bf050bc9715504653281337fab0d6989d0e4")
        self.assertEqual(Counter(Counter(s["input_sha256"] for s in specs).values()), {2: 18})
        for order in study.ORDERS:
            flags = study.branch_paths.stdin("fork", order)[4096:]
            n = 131072
            self.assertEqual(Counter(flags), {0: n // 2, 1: n // 2})
            shift = 6 * n * sum(range(80))
            sums = [sum(80 * (1 + 6 * i) + shift for i, flag in enumerate(flags) if flag == bit) for bit in (0, 1)]
            for selector, head in enumerate(COUNTS):
                raw = bytes([selector]) + bytes(4095) + flags
                self.assertEqual(study.stdin(head, order), raw)
                pair = [s for s in specs if s["order"] == order and s["head"] == head]
                self.assertCountEqual([s["form"] for s in pair], ["direct", "calculated"])
                for spec in pair:
                    self.assertEqual((spec["visits"], spec["instructions"]), (10485760, COUNTS[head][0]))
                    self.assertEqual(spec["input_sha256"], study.benchmark.sha(raw))
                    self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<QQ", *sums)))

    def test_only_the_compare_address_may_differ(self):
        direct = bytes.fromhex("48 8d 46 ff 80 7e 00 00 75 07")
        calculated = bytes.fromhex("48 8d 46 ff 80 78 01 00 75 07")
        study.check_layout(direct * 6, calculated * 6)
        for left, right in ((direct * 5, calculated * 5), (direct * 6, calculated * 6 + b"\x90"),
                            (direct * 6, (calculated[:-1] + b"\x08") * 6)):
            with self.assertRaisesRegex(ValueError, "layout"):
                study.check_layout(left, right)

    def test_head_arm_latch_and_pass_boundaries(self):
        for n, (_, blocks, heads, pairs, changes) in COUNTS.items():
            for order, flips in zip(study.ORDERS, changes, strict=True):
                self.assertEqual(study.samples(n, order), dict(blocks=blocks, sampled_heads=heads, sampled_pages=32,
                                                              branch_pairs=pairs, changes=flips))
        end, stop = 19 + study.span(3), COUNTS[3][0] - 13
        positions = [18, 19, 21, 22, 24, 25, 26, 27, end - 11, end - 3, end - 2, end + 2, end + 3, stop - 1, stop]
        with mock.patch.object(study, "sample_positions", return_value=positions):
            self.assertEqual(study.samples.__wrapped__(3, "sorted"),
                             dict(blocks=15, sampled_heads=4, sampled_pages=2, branch_pairs=5, changes=4))

    def test_distinct_clients_and_six_orders_per_pair(self):
        prior = study.transfer
        with mock.patch.multiple(study.model, NEW_CLIENT=prior.BEFORE_INDEXED_CLIENT, NEW_SOURCE=prior.BEFORE_INDEXED):
            with mock.patch.object(study.stream, "measure") as measure:
                with self.assertRaisesRegex(ValueError, "two distinct clients"):
                    study.capture(None, None, {})
                measure.assert_not_called()
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        meta = data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]), (prior.BEFORE_INDEXED, prior.BEFORE_INDEXED_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"]), (False, ["-rep_bytes"]))
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 36, 648))
        first = result["cases"][0]
        self.assertEqual((first["native_ns"], first["before_ns"], first["current_ns"]), (1750, 3786, 3783))
        self.assertEqual((first["current_changes"], first["current_periodic_changes"]), (3785, 2))
        self.assertEqual((len(result["comparisons"]), len(result["matched"])), (12, 18))
        for item in result["comparisons"]:
            self.assertEqual((item["random_over_sorted"]["native"], item["bursts_over_sorted"]["native"]), (5, 2))
        for item in result["matched"]:
            self.assertEqual(item["calculated_over_direct"], dict(native=3, before=1, current=1))

    def test_reject_wrong_elf_schedule_counts_and_unstable_observations(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before_source", "current"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: None})))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        for field in ("instructions", "movs_entries", "blocks", "changes", "branch_pairs", "addresses",
                      "regions", "indirect", "divides", "excess_x4"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "direct-3-random" and row["variant"] == "before":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in data["rows"] if r["variant"] == "current")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
