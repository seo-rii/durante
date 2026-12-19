"""Independent circuit periods, partition sums, and synthetic crossover receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import branch_circuit as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        ns = reps[name, arm] * (100 if spec["order"] == "shuffle" else 200)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=3 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=700_000,
                                   **study.samples(spec))
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=10))
        rows.append(row)
    return dict(meta=study.identity(), cpu=3, model="synthetic", kernel="test", rows=rows)


class BranchCircuit(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_same_byte_histograms_work_and_four_sums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "24f4810d49bbdc32d4728731358007126bf955d3c75149d21021c5bfe118262a")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        for spec in specs:
            group = spec["group"]
            raw = study.fixture(group, spec["order"])[0]
            self.assertEqual(len(raw), 54_600)
            self.assertEqual(spec["instructions"], 73_382_429)
            self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
            counts = Counter(raw)
            self.assertEqual(counts, Counter(study.fixture(group, "repeat")[0]))
            if group in ("both-4", "both-24", "both-28"):
                self.assertEqual(counts, {8: 13650, 10: 13650, 12: 13650, 14: 13650})
            a, b, c, d = (96 * x * counts[x] for x in (8, 10, 12, 14))
            self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<4Q", a+c, b+d, a+b, c+d)))

    def test_periods_of_each_branch_and_single_branch_control(self):
        specs = list(study.cases())
        self.assertEqual([s["block_period"] for s in specs if s["order"] == "repeat"],
                         [20, 120, 125, 130, 140, 120])
        for spec in specs:
            group, order = spec["group"], spec["order"]
            raw = study.fixture(group, order)[0]
            first, second = (bytes(x & bit for x in raw) for bit in (2, 4))
            visits = len(raw) if order == "shuffle" else int(group.split("-")[1])
            self.assertEqual(spec["block_period"], visits * 5)
            self.assertEqual((first + first).find(first, 1), visits)
            if group == "single-24":
                self.assertEqual(second, bytes(len(raw)))
                self.assertEqual(first, bytes(x & 2 for x in study.fixture("both-24", order)[0]))
            else:
                self.assertEqual((second + second).find(second, 1), visits)

    def test_sample_positions_at_arm_and_wrap_boundaries(self):
        head = 15
        wrap = head + 14 * 54_600
        last = head + 14 * (5_241_600 - 1)
        targets = [head - 1, head, head + 2, head + 3, head + 4, head + 5, head + 6, head + 7,
                   head + 8, head + 9, wrap - 14, wrap, wrap + 5, last + 13, last + 14]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            fixed, first, second, latch = study.sample_plan.__wrapped__()
        self.assertEqual(first, [0, 0, 54_599, 0])
        self.assertEqual(second, [0, 0, 0])
        self.assertEqual((fixed, latch), (dict(blocks=15, addresses=4, regions=2, branch_pairs=6), 1))
        self.assertEqual(study.model.fingerprint([study.samples(s) for s in study.cases()]),
                         "0a878ff7679e6b4eb2791dab521851729889525c6a75eefd861040710159da1c")

    def test_all_six_orders_with_no_assumed_speedup(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for sequence in orders.values():
            self.assertCountEqual(zip(*[iter(sequence)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, prices: work["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual([r["shuffle_over_repeat"]["native"] for r in result["comparisons"]], [0.5] * 6)
        for row in result["cases"]:
            self.assertEqual(row["native_ns"], 350 if row["order"] == "shuffle" else 700)
            self.assertEqual(row["before_ns"], row["changes"])
            self.assertEqual(row["current_ns"] + 10, row["changes"])

    def test_reject_modified_identity_schedule_and_samples(self):
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "current", "before"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        rows = self.data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=changed))
        for field in ("instructions", "movs_bytes", "changes", "addresses", "branch_pairs", "divides", "version"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "both-25-repeat" and row["variant"] == "current":
                    if field == "version":
                        row["activity"]["version"] = 1
                        del row["activity"]["periodic_changes"], row["activity"]["write_evictions"]
                        del row["activity"]["load_delay_x4"], row["activity"]["overlapped_divides"], row["activity"]["bounded_hops"]
                    else:
                        target = row if field in row else row["activity"]
                        target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
