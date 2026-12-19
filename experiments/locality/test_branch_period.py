"""Check branch density, input periods, weighted sums and matched crossover receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import branch_period as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        ns = 100 * repeats[name, arm] * {"exact": 1, "noisy": 2, "random": 4}[spec["order"]]
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 5)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            counts, _ = study.samples(spec["period"], spec["order"])
            periodic = 107 if arm == "before" else 211
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=7500000,
                                   **counts, **activity_v2(periodic_changes=periodic))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class BranchPeriod(TestCase):
    def test_equal_work_and_weighted_partition_sums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "2549027a9cb242db11ed41865354191bdec1da5dc44ae32228c20efe4c119bee")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 39)
        for period in study.PERIODS:
            group = [s for s in specs if s["period"] == period]
            self.assertEqual(len({s["expected_sha256"] for s in group}), 3)
            histogram = Counter(study.fixture(period, "exact"))
            for spec in group:
                self.assertEqual((spec["visits"], spec["instructions"]), (8347680, 62607628))
                raw = study.fixture(period, spec["order"])
                self.assertEqual(Counter(raw), histogram)
                self.assertEqual(spec["taken"], (8347680 // period) * (period // 2))
                passes = spec["passes"]
                self.assertEqual(len(raw) * passes, 8347680)
                offset = len(raw) * sum(range(passes))
                sums = [sum(i * passes + offset for i, x in enumerate(raw, 1) if x & 2 == flag)
                        for flag in (0, 2)]
                self.assertEqual(study.benchmark.sha(pack("<QQ", *sums)), spec["expected_sha256"])
                packet = raw.ljust(45056, b"\0") + pack("<I", len(raw))
                self.assertEqual(study.benchmark.sha(packet), spec["input_sha256"])

    def test_exact_motifs_sparse_swaps_and_random_control(self):
        for period in study.PERIODS:
            exact, noisy, random = [study.fixture(period, k) for k in ("exact", "noisy", "random")]
            for raw in (exact, noisy, random):
                self.assertEqual(bytes(bool(b & 4) for b in raw), study.markers(len(raw)))
                flags = bytes(b & 2 for b in raw)
                self.assertEqual((flags + flags).find(flags, 1), period if raw == exact else len(raw))
            for start in range(0, len(exact), 128):
                delta = [x ^ y for x, y in zip(exact[start:start + 128], noisy[start:start + 128]) if x != y]
                self.assertEqual(delta, [2, 2] if start + 128 <= len(exact) else [])
            mismatches = sum((x ^ y) & 2 != 0 for x, y in zip(random, random[period:]))
            self.assertTrue(0.45 < mismatches / (len(random) - period) < 0.55)

    def test_dense_target_without_a_repeating_full_path_at_any_phase(self):
        for length in study.LENGTHS:
            marks = study.markers(length)
            self.assertTrue(all(sum(marks[i:i + 8]) == 1 for i in range(0, length, 8)))
            self.assertEqual(marks[-1], 1)
            # Even the projection that merges the two arms and latches
            # cannot replay a complete 256-block trace with period <= 128.
            path = b"".join(b"HAL" if mark else b"HA" for mark in marks)
            route = path + path[:256]
            recent = set()
            for i in range(len(path) + 128):
                if i > 128:
                    recent.remove(route[i - 129:i - 1])
                window = route[i:i + 128]
                self.assertTrue(59 <= window.count(b"H") <= 61)
                self.assertNotIn(window, recent)
                recent.add(window)

    def test_head_arm_and_latch_boundaries_wrap_and_final_exit(self):
        data = bytearray(16)
        data[2], data[3], data[15] = 6, 2, 4
        marks = bytes(int(bool(v & 4)) for v in data)
        offsets = (-1, 0, 2, 3, 6, 14, 16, 17, 20, 21, 24, 25, 116, 119, 120, 123, 236, 239, 240)
        with mock.patch.multiple(study, VISITS=32, markers=lambda _: marks,
                                 sample_positions=lambda _: [15 + x for x in offsets]):
            plan = study.sample_plan.__wrapped__(16)
        self.assertEqual(plan[1:], ([0, 0, 2, 2, 3, 0], [0, 0, 2, 2, 0],
                                   [(2, True)] * 2 + [(15, True)] * 2 + [(15, False)] * 2))
        with mock.patch.multiple(study, sample_plan=lambda _: plan, fixture=lambda *_: data):
            self.assertEqual(study.samples.__wrapped__(12, "exact"),
                             (dict(blocks=19, addresses=11, regions=1, branch_pairs=12, changes=3), 2))
        samples = [study.samples(s["period"], s["order"]) for s in study.cases()]
        self.assertEqual(study.model.fingerprint(samples),
                         "74cc2a6bd9c5ce8962747d664b44b1872905f95218b67f6107e9d560cf956299")


class Crossover(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_six_orders_and_matched_period_ratios(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3, strict=True), permutations(("native", "before", "current")))
        report = study.score(self.data)
        self.assertEqual((report["authority"], report["inputs"], report["launches"]), ("diagnostic_only", 39, 702))
        for case in report["cases"]:
            self.assertEqual((case["before_periodic_changes"], case["current_periodic_changes"]), (107, 211))
            self.assertGreater(case["changes"], case["head_changes"])
        self.assertEqual([x["period"] for x in report["comparisons"]], list(study.PERIODS))
        for pair in report["comparisons"]:
            self.assertEqual(pair["random_over_exact"]["native"], 4)
            self.assertEqual(pair["noisy_over_exact"]["native"], 2)
            self.assertEqual(pair["random_over_noisy"]["native"], 2)

    def test_reject_wrong_registration_schedule_or_repeated_counter_errors(self):
        # Only observations change here. Reuse the checked registration for all corruptions.
        self.enterContext(mock.patch.object(study, "cases", return_value=tuple(study.cases())))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, meta=dict(self.data["meta"], binary_sha256="")))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for field in ("instructions", "branch_pairs", "changes", "addresses", "regions"):
            changed = deepcopy(self.data)
            for row in changed["rows"]:
                if row["case"] == "period-17-random" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        changed = deepcopy(self.data)
        next(r for r in changed["rows"] if r["variant"] == "before")["activity"]["periodic_changes"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(changed)
