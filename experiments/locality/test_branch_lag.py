"""Check branch sequences, partition sums and synthetic crossover receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import branch_lag as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    targets = {name: study.samples(name) for name in study.PATTERNS}
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        ns = reps[name, arm] * (100 if name == "random" else 200)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=500000,
                                   **targets[name])
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=23))
        rows.append(row)
    return dict(meta=study.identity(), cpu=7, model="synthetic", kernel="test", rows=rows)


class BranchLag(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_equal_work_and_balanced_partitions(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "d8abeba7c00f26fc6535a46a9630f3c0d42b6e86e03b280d83bfc9d29340ad09")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 7)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 1)
        for spec in specs:
            raw = study.fixture(spec["pattern"])
            self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
            self.assertEqual((spec["visits"], spec["instructions"]), (6291456, 81788958))
            self.assertEqual(Counter(raw), {8: 16384, 10: 16384, 12: 16384, 14: 16384})
            sums = [96 * sum(x for x in raw if x & mask == flag) for mask in (2, 4) for flag in (0, mask)]
            self.assertEqual(study.benchmark.sha(pack("<4Q", *sums)), spec["expected_sha256"])

    def test_fixed_phase_noise_and_independent_flags(self):
        base = study.fixture("repeat")
        noisy = study.fixture("noisy")
        for i in range(0, 65536, 32):
            diff = [x ^ y for x, y in zip(base[i:i+32], noisy[i:i+32]) if x != y]
            self.assertEqual(diff, [6])
        phases = study.fixture("phase")
        self.assertNotEqual(phases, base)
        rotations = {base[i:i+64] for i in range(8)}
        self.assertTrue(all(phases[i:i+64] in rotations for i in range(0, 65536, 64)))
        for mask, fixed in ((2, "first"), (4, "second")):
            for name in study.PATTERNS:
                flags = bytes(x & mask for x in study.fixture(name))
                if name in ("repeat", fixed):
                    self.assertEqual(flags, bytes(x & mask for x in base))
                    self.assertEqual((flags + flags).find(flags, 1), 8)
                else:
                    self.assertEqual((flags + flags).find(flags, 1), 65536)
                flips = flags.count(bytes([0, mask])) + flags.count(bytes([mask, 0]))
                if name == "runs":
                    self.assertLess(flips, 1000)
                if name in ("first", "second", "random") and name != fixed:
                    self.assertTrue(30000 < flips < 35000)

    def test_four_blocks_wrap_and_distinct_latch_pcs(self):
        start, wrap, last = 15, 15 + 65536 * 13, 15 + 6291455 * 13
        targets = [start - 1, start, start + 2, start + 3, start + 4, start + 5, start + 6, start + 7,
                   start + 12, start + 20, start + 33, wrap, wrap + 5, last + 12, last + 13]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            plan = study.sample_plan.__wrapped__()
        self.assertEqual(plan[1:], ([0, 0, 0], [0, 0, 0], [0, 0, 1, 2, 6291455]))
        with mock.patch.object(study, "sample_plan", return_value=plan):
            self.assertEqual(study.samples("repeat"),
                             dict(blocks=15, addresses=3, regions=1, branch_pairs=7, changes=1))
        self.assertEqual(study.model.fingerprint([study.samples(p) for p in study.PATTERNS]),
                         "9425efb8d367fd0b984302363eafee7fb9a6962a028f5da4de0d0eabcf263321")

    def test_crossover_and_raw_changes(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (7, 126))
        self.assertEqual([r["random_over_pattern"]["native"] for r in result["comparisons"]], [0.5] * 6)
        for row in result["cases"]:
            self.assertEqual(row["native_ns"], 350 if row["pattern"] == "random" else 700)
            self.assertEqual(row["before_ns"], row["changes"])
            self.assertEqual(row["current_ns"], row["changes"] - 23)

    def test_reject_identity_schedule_and_counter_changes(self):
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        rows = self.data["rows"]
        for altered in (rows[1:], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=altered))
        for field in ("instructions", "stos_entries", "changes", "addresses", "blocks", "branch_pairs", "divides"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "repeat" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
