"""Verify single-fork control inputs, sample ordinals and synthetic crossovers."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import accumulate, permutations
from struct import iter_unpack, pack
from unittest import TestCase, mock

from experiments.locality import single_fork as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    specs = list(study.cases())
    samples = {s["order"]: study.samples(s) for s in specs}
    for spec, arm in study.stream.crossover(specs):
        name = spec["case"]
        reps[name, arm] += 1
        ns = 100 * reps[name, arm] * (3 if spec["form"] == "alias" else 1)
        if spec["order"] == "shuffled":
            ns *= 2
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            periodic = 17 if arm == "current" and spec["order"] == "regular" else 2
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=700_000,
                                   **activity_v2(periodic_changes=periodic), **samples[spec["order"]])
        rows.append(row)
    return dict(meta=study.identity(), cpu=6, model="synthetic", kernel="test", rows=rows)


class SingleFork(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_equal_work_row_multiset_and_order_sensitive_sums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "b87be3d0047b3631ede7811b8eaf54ae2ee66a3046cc957b00435018ac9e24e6")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual({s["instructions"] for s in specs}, {100_663_332})
        self.assertEqual({s["visits"] for s in specs}, {2_097_152})
        self.assertEqual({s["taken"] for s in specs}, {1_048_576})
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 8)
        multisets = set()
        for order, period in zip(study.ORDERS, (64, 128, 16384, 524288), strict=True):
            raw = study.stdin("register", order)[4096:]
            self.assertEqual(len(raw), 1 << 20)
            multisets.add(study.benchmark.sha(b"".join(sorted(raw[i:i+16] for i in range(0, len(raw), 16)))))
            maxima = [max(row) for row in iter_unpack("<4I", raw)]
            flags = bytes(m & 1 for m in maxima)
            self.assertEqual(flags.count(1), 32768)
            self.assertEqual(8 * (flags + flags).find(flags, 1), period)
            flips = flags.count(b"\0\1") + flags.count(b"\1\0")
            carried = 32 * sum(sum(accumulate(row, max)) for row in iter_unpack("<4I", raw))
            offset = 65536 * sum(range(32))
            sums = [sum(32 * (m + 2_097_152 - i) - offset for i, m in enumerate(maxima) if m % 2 == bit)
                    for bit in (0, 1)]
            for spec in (s for s in specs if s["order"] == order):
                form = spec["form"]
                self.assertEqual(spec["block_period"], period)
                self.assertEqual(spec["transitions"], 32 * flips + 31 * (flags[0] != flags[-1]))
                selector = {"register": 0, "disjoint": 320, "alias": 256}[form]
                payload = pack("<I4092x", selector) + raw
                self.assertEqual(payload, study.stdin(form, order))
                self.assertEqual(spec["input_sha256"], study.benchmark.sha(payload))
                state = carried % 2**32 if form == "alias" else maxima[-1]
                self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<QQI", *sums, state)))
        self.assertEqual(len(multisets), 1)

    def test_separate_inner_exit_and_fork_histories(self):
        head = 21
        wrap = head + 48 * 65536
        last = head + 48 * (2_097_152 - 1)
        targets = [head + x for x in (-1, 0, 2, 3, 11, 12, 29, 30, 38, 39, 40, 41, 43, 44)]
        targets.extend([wrap - 9, wrap + 39, last + 47, last + 48])
        with mock.patch.object(study, "sample_positions", return_value=targets):
            fixed, stable, fork = study.sample_plan.__wrapped__()
        self.assertEqual(fixed, dict(blocks=18, addresses=6, regions=1, branch_pairs=9))
        self.assertEqual((stable, fork), (2, [0, 0, 65535, 0]))
        fixed, stable, fork = study.sample_plan()
        self.assertEqual(fixed, dict(blocks=24573, addresses=18493, regions=256, branch_pairs=21514))
        self.assertEqual((stable, len(fork)), (6830, 1015))
        self.assertEqual([study.samples(s)["changes"] for s in study.cases()], [7371, 7303, 7334, 7329] * 3)

    def test_six_orders_and_paired_ratios(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        for row in result["cases"]:
            self.assertEqual(row["changes"] - row["fork_changes"], 6830)
            self.assertEqual(row["before_ns"], row["changes"] - 2)
            self.assertEqual(row["current_ns"], row["changes"] - (17 if row["order"] == "regular" else 2))
        self.assertEqual([c["shuffled_over_regular"]["native"] for c in result["comparisons"]], [2] * 3)
        for dependency in result["dependencies"]:
            self.assertEqual(dependency["alias_over_disjoint"], dict(native=3, before=1, current=1))

    def test_reject_altered_identity_schedule_work_or_samples(self):
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        rows = self.data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=changed))
        for arm, field in (("before", "instructions"), ("current", "stos_entries"), ("before", "changes"),
                           ("current", "addresses"), ("before", "branch_pairs"), ("current", "write_evictions"),
                           ("before", "version"), ("current", "version")):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "alias-regular" and row["variant"] == arm:
                    if field == "version":
                        row["activity"] = dict({k: row["activity"][k] for k in study.model.native.ACTIVITY}, version=1)
                    else:
                        target = row if field in row else row["activity"]
                        target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
