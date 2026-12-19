"""Check the two array streams and synthetic crossover without running clients."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack_from
from unittest import TestCase, mock

from experiments.locality import two_reads as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    specs = list(study.cases())
    samples = {(s["case"], k): study.samples(s, current=k == "current")
               for s in specs for k in ("before", "current")}
    for spec, arm in study.stream.crossover(specs):
        name = spec["case"]
        reps[name, arm] += 1
        ns = reps[name, arm] * {"balanced-random": 300, "biased-random": 200}.get(name, 100)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=3 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            periodic = min(samples[name, arm]["changes"], 3 if arm == "before" else 7)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=500_000,
                                   **activity_v2(periodic_changes=periodic), **samples[name, arm])
        rows.append(row)
    return dict(meta=study.identity(), cpu=7, model="synthetic", kernel="test", rows=rows)


class TwoReads(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_per_index_pairs_signed_winners_and_fixed_work(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "c029144f5c3b96d5940ad44617d21b4f2ec9a2ac92beeeb8984f8536faf78422")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 9)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 9)
        self.assertEqual({s["instructions"] for s in specs}, {134_217_756})
        self.assertEqual({s["visits"] for s in specs}, {8_388_608})

        def arrays(raw):
            return unpack_from("<131072i", raw), unpack_from("<131072i", raw, 524288)

        low, high = arrays(study.fixture("fixed", "left")[0])
        self.assertTrue(all(a < b for a, b in zip(low, high)))
        self.assertTrue(any(a < 0 <= b for a, b in zip(low, high)))
        for spec in specs:
            group, order = spec["group"], spec["order"]
            raw, flags, _ = study.fixture(group, order)
            self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
            left, right = arrays(raw)
            self.assertTrue(all((a, b) in ((lo, hi), (hi, lo)) for a, b, lo, hi in zip(left, right, low, high)))
            self.assertEqual(flags, bytes(b < a for a, b in zip(left, right)))
            sums = [64 * sum(a & 0xffffffff for a, b in zip(winners, others) if a < b)
                    for winners, others in ((left, right), (right, left))]
            self.assertEqual(study.benchmark.sha(pack("<QQ", *sums)), spec["expected_sha256"])
            self.assertEqual(spec["taken"], 64 * flags.count(1))
            flips = flags.count(b"\0\1") + flags.count(b"\1\0")
            self.assertEqual(spec["transitions"], 64 * flips + 63 * (flags[0] != flags[-1]))
            if group == "fixed":
                self.assertEqual(flags, bytes([int(order == "right")]) * 131072)
            else:
                denominator = 2 if group == "balanced" else 8
                self.assertEqual(spec["taken"], 8_388_608 // denominator)
                period = (flags + flags).find(flags, 1)
                width = {"alternating": 1, "periodic": 4, "long": 1024}.get(order)
                self.assertEqual(period, denominator * width if width else 131072)

    def test_both_guards_comparison_and_latch_have_separate_histories(self):
        wrap = 16 + 16 * 131072
        last = 16 * 8_388_608
        targets = [15, 16, 17, 18, 21, 22, 25, 26, 27, 28, wrap - 10, wrap + 6, last + 15, last + 16]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            plan = study.sample_plan.__wrapped__()
        self.assertEqual(plan, (14, 6, [0, 0, 131071, 0], 1, 6, 3))
        samples = [study.samples(s) for s in study.cases()]
        self.assertEqual([s["changes"] for s in samples], [4095, 4054, 4093, 4250, 1790, 1892, 1384, 0, 0])
        for sample in samples:
            self.assertEqual(sample, dict(blocks=32770, addresses=0, regions=0,
                                          branch_pairs=28673, changes=sample["changes"]))

        for spec, old in zip(study.cases(), samples, strict=True):
            self.assertEqual(study.samples(spec, current=True), dict(old, addresses=16398, regions=256))

    def test_six_orders_and_both_v2_arms(self):
        order = defaultdict(list)
        for row in self.data["rows"]:
            order[row["case"]].append(row["variant"])
        for labels in order.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: 1 + work["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (9, 162))
        self.assertEqual(result["cases"][0]["native_ns"], 1050)
        self.assertEqual(len(result["comparisons"]), 7)
        for row in result["cases"]:
            for arm, cap in (("before", 3), ("current", 7)):
                self.assertEqual(row[arm + "_periodic_changes"], min(cap, row["changes"]))
                self.assertEqual(row[arm + "_ns"], 1 + max(0, row["changes"] - cap))
        for pair in result["comparisons"]:
            ratio = 2 if pair["case"].startswith("biased-") else 3
            self.assertEqual(pair["random_over_control"]["native"], ratio)

    def test_reject_changed_pins_schedule_work_samples_or_legacy_arm(self):
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        rows = self.data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=changed))
        for arm, field in (("before", "instructions"), ("current", "movs_entries"), ("before", "changes"),
                           ("current", "addresses"), ("current", "regions"), ("before", "addresses"),
                           ("before", "branch_pairs"), ("current", "write_evictions"),
                           ("before", "version"), ("current", "version")):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "balanced-random" and row["variant"] == arm:
                    if field == "version":
                        row["activity"] = dict({k: row["activity"][k] for k in study.model.native.ACTIVITY}, version=1)
                    else:
                        target = row if field in row else row["activity"]
                        target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
