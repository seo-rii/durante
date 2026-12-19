"""Check permutation receipts, unequal paths, and synthetic crossover validation."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import branch_holdout as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, form, order = spec["case"], spec["form"], spec["order"]
        reps[name, arm] += 1
        ns = 100 * reps[name, arm] * (tuple(study.PATHS).index(form) + 1) * (3 if order == "random" else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=600_000,
                                   **study.samples(form, order))
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=100))
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class BranchHoldout(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_permutations_and_weighted_excesses(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "2251927636231ae1f354cd981499ec28cc7a3ba193e6c790c3ad02ca668624fe")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 4)
        for order in study.ORDERS:
            raw, bands, _ = study.fixture(order)
            values = unpack("<65536H", raw)
            self.assertEqual(sorted(values), list(range(65536)))
            self.assertEqual(Counter(bands), {0: 32768, 1: 31744, 2: 1024})
            sums = []
            for limit in (0, 32767, 64511):
                first = sum(i * (v - limit) for i, v in enumerate(values, 1) if v > limit)
                excess = sum(range(65536 - limit))
                sums.append(96 * first + 65536 * 4560 * excess)
            group = [s for s in specs if s["order"] == order]
            self.assertEqual([s["instructions"] for s in group], [78_938_617, 78_938_617, 85_230_073])
            for spec in group:
                self.assertEqual(spec["input_sha256"], study.benchmark.sha(raw))
                self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<QQQ", *sums)))

    def test_sample_boundaries_and_fallthrough(self):
        self.assertEqual(study.widths("fork"), (10, 15, 18))
        self.assertEqual(study.widths("guards"), (10, 15, 18))
        self.assertEqual(study.widths("rare"), (12, 15, 18))
        # One sample per block at the start of each band and on the last
        # visit. Only the fall-through latch observes the exit here.
        mid = 15 + 32768 * 10
        high = mid + 31744 * 15
        last = high + 1023 * 18
        span = last + 18 + 2 - 12
        targets = [15, 18, 22, mid, mid + 3, mid + 12, high, high + 3, high + 12,
                   last, last + 3, last + 17, 12 + span - 2, 12 + 96 * span - 1]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            actual = study.samples.__wrapped__("fork", "sorted")
        self.assertEqual(actual, dict(blocks=14, addresses=4, regions=3, branch_pairs=8, changes=4))
        samples = {s["case"]: study.samples(s["form"], s["order"]) for s in study.cases()}
        self.assertEqual(study.model.fingerprint(samples),
                         "18007913c5bdffa6e20a7b287e28b01e39cf1038365ec0a125c1f853108673c8")

    def test_crossover_median_and_raw_changes(self):
        arms = defaultdict(list)
        for row in self.data["rows"]:
            arms[row["case"]].append(row["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda w, p: w["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 1050)
        for row in result["cases"]:
            self.assertEqual(row["before_ns"], row["changes"])
            self.assertEqual(row["current_ns"] + 100, row["changes"])
        self.assertEqual([r["random_over_tiles"]["native"] for r in result["comparisons"]], [3] * 3)
        self.assertEqual([r["guards_over_fork"]["native"] for r in result["matched"]], [2] * 4)

    def test_reject_altered_crossover_and_activity_versions(self):
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][1:]))
        for arm in ("current", "before"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["variant"] == arm:
                    if arm == "current":
                        row["activity"].update(version=1)
                        del row["activity"]["periodic_changes"], row["activity"]["write_evictions"]
                        del row["activity"]["load_delay_x4"], row["activity"]["overlapped_divides"], row["activity"]["bounded_hops"]
                    else:
                        row["activity"].update(version=2, overlapped_divides=0, bounded_hops=0, load_delay_x4=0, write_evictions=0, periodic_changes=0)
            with self.subTest(arm=arm), self.assertRaisesRegex(ValueError, "activity version"):
                study.score(data)
        for field in ("instructions", "branch_pairs", "addresses", "changes", "divides"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "rare-random" and row["variant"] == "current":
                    target = row if field == "instructions" else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
