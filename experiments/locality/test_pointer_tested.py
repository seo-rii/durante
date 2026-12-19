"""Check pointer cycles, ordered payload sums, reuse and crossover receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack_from
from unittest import TestCase, mock

from experiments.locality import pointer_tested as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        scale = 2 if spec["form"] == "next" else 1
        ns = (300 if spec["order"] == "random" else 100) * reps[name, arm] * scale
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            raw, _ = study.samples(spec["form"], spec["order"])
            delay = 19 if arm == "current" else 0
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=500000, **raw,
                                   **activity_v2(load_delay_x4=delay))
        rows.append(row)
    return dict(meta=study.identity(), cpu=4, model="synthetic", kernel="test", rows=rows)


class PointerTested(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_one_cycle_and_same_edges_at_fixed_work(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "3a167a54285c984abed06b38f31e4085dcd64ec599343c15c2b95dd28f47389c")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 10)
        self.assertEqual({s["instructions"] for s in specs}, {86769699})
        self.assertEqual({s["visits"] for s in specs}, {8388608})
        self.assertEqual(study.cycle("near"), (0, 1))
        self.assertEqual(study.cycle("far"), (0, 131072))
        self.assertEqual(study.cycle("linear"), tuple(range(262144)))
        for order in study.ORDERS:
            ring = study.cycle(order)
            self.assertEqual(len(ring), len(set(ring)))
            a, b = (study.stdin(form, order) for form in ("next", "same"))
            self.assertEqual((a[:4], b[:4], a[4:] == b[4:]), (pack("<I", 0), pack("<I", 1), True))
            links = unpack_from("<262144I", a, 4)
            self.assertEqual(ring[0], 0)
            self.assertEqual(tuple(links[i] for i in ring), ring[1:] + (0,))

    def test_rolled_hash_matches_stepwise_payload_walk(self):
        for form in ("next", "same"):
            ring = (0, 91, 7, 240)
            ids = (ring[1:] + ring[:1] if form == "next" else ring) * 128
            h = 0
            for i in ids:
                h = ((h << 2) + h + i) & ((1 << 64) - 1)
            self.assertEqual(study.output(form, ring, len(ids)), pack("<QQ", sum(ids), h))
            with self.assertRaises(ValueError):
                study.output(form, ring, len(ids) - 1)

    def test_sample_boundaries_and_target_reuse(self):
        first = 15 + 11 * 262144 + 5
        end = first + 10 * 8388608
        positions = [0, 15, 25, 26, first - 6, first, first + 2, first + 3, first + 9, first + 10, end - 1]
        with mock.patch.object(study, "sample_positions", return_value=positions):
            plan = study.sample_plan.__wrapped__()
        self.assertEqual(plan, (11, [0, 0, 1, 262143],
                                [(0, True), (0, True), (0, False), (0, False), (1, True), (8388607, False)]))
        for order, regions, cold, far in (("linear", (4345, 4344), 5811, 0), ("random", (4329, 4326), 5732, 6075),
                                          ("small", (272, 272), 16, 5262), ("near", (257, 257), 1, 0),
                                          ("far", (258, 258), 2, 6079)):
            for form, count in zip(("next", "same"), regions, strict=True):
                raw, reuse = study.samples(form, order)
                self.assertEqual(raw, dict(blocks=21181, addresses=21180, regions=count, branch_pairs=21177, changes=0))
                self.assertEqual(reuse, dict(sampled_heads=6079, cold_target_pages=cold, hops_at_least_4k=far))

    def test_crossover_and_unconstrained_delays(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for sequence in orders.values():
            self.assertCountEqual(zip(*[iter(sequence)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: 1 + work["load_delay_x4"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (10, 180))
        self.assertEqual(result["cases"][0]["native_ns"], 700)
        for row in result["cases"]:
            self.assertEqual((row["before_ns"], row["current_ns"]), (1, 20))
        self.assertEqual([p["ratios"]["native"] for p in result["comparisons"]], [3, 3, 1] * 2 + [2] * 5)

    def test_reject_changed_identity_schedule_or_consistent_wrong_counts(self):
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        rows = self.data["rows"]
        for altered in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=altered))
        for arm, field in (("before", "instructions"), ("current", "addresses"), ("before", "regions"),
                           ("current", "branch_pairs"), ("before", "changes"), ("current", "indirect")):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "next-far" and row["variant"] == arm:
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
