"""Check the grid oracle, exact work and synthetic sparse receipts."""
from collections import defaultdict
from copy import deepcopy
from itertools import permutations
from struct import iter_unpack, unpack, unpack_from
from unittest import TestCase, mock

from experiments.locality import dense_rows as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    _, addresses, target = study.plan()
    rows = []
    for spec, arm in study.stream.crossover(study.cases()):
        full = int(spec["layout"] == "full")
        row = dict(case=spec["case"], variant=arm, arm="native" if arm == "native" else "v15",
                   cpu_ns=100 * (1 + full), wall_ns=300)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            extra = activity_v2(load_delay_x4=100 * (1 + full * (arm == "current")))
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), addresses=addresses, regions=1,
                                   pressure_x128=1_000_000, **extra, **target)
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, model="synthetic", kernel="test", rows=rows)


class DenseRows(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_edges_against_cell_recurrence(self):
        for weights in (b"", bytes(range(8)), bytes([7] * 11), study.WEIGHTS[:57], study.WEIGHTS[::-1][:43]):
            for rows in (1, 2, 15, 74):
                previous = [3 * j for j in range(len(weights) + 1)]
                right = []
                for i in range(1, rows):
                    current = [2 * i]
                    for j, w in enumerate(weights, 1):
                        current.append(min(current[-1] + 3, previous[j] + 2, previous[j - 1] + w))
                    right.append(current[-1])
                    previous = current
                self.assertEqual(study.edges(weights, rows), (tuple(right), tuple(previous)))

    def test_offsets_outputs_and_registration(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "fff9f1e814fe678d9ea5454b310c0cb080acc2801a0bcbec55e372a3179042b6")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 6)
        for spec in specs:
            data = study.payload(spec["index"])
            index = unpack_from("<I", data)[0]
            width = 2 << (index // 4)
            slots = 1024 if index & 1 else 2
            self.assertEqual((width, slots * 4096 * width), (spec["width"], spec["table_bytes"]))
            self.assertEqual(spec["carry"], "reload" if index & 2 else "reg")
            self.assertEqual(study.benchmark.sha(data), spec["input_sha256"])
            right, bottom = study.edges(data[4:], 1024)
            output = study.output(width, spec["layout"])
            self.assertEqual(study.benchmark.sha(output), spec["expected_sha256"])
            trace = list(iter_unpack("<II", output[:-4096 * width]))
            self.assertEqual(trace, [(i % slots * 4096 * width, value) for i, value in enumerate(right, 1)] * 2)
            self.assertEqual(unpack("<4096" + study.FORMATS[width], output[-4096 * width:]), bottom)
            self.assertEqual(trace[-1][1], bottom[-1])
            self.assertEqual(spec["cells"], 2 * 1023 * 4095)
            self.assertEqual(spec["instructions"], 134_158_394)

    def test_target_boundaries(self):
        self.assertEqual(study.plan(), (134_158_394, 32726, dict(blocks=32756, branch_pairs=32746, changes=12)))
        head = 24 + 4 * 8192 + 4 + 5 * 4096 + 1 + 8
        end = head + 4095 * 16
        targets = [0, head - 1, head, head + 15, end - 16, end - 1, end, end + 7, end + 15]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            _, count, raw = study.plan.__wrapped__()
        self.assertEqual((count, raw), (5, dict(blocks=9, branch_pairs=4, changes=2)))

    def test_crossover_and_single_factor_comparisons(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["load_delay_x4"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        pairs = {(p["case"], p["reference"]) for p in result["comparisons"]}
        self.assertEqual(len(pairs), 20)
        for pair in result["comparisons"]:
            case, ref = pair["case"].split("-"), pair["reference"].split("-")
            self.assertEqual(sum(x != y for x, y in zip(case, ref)), 1)
            ratio = 2 if case[-1] != ref[-1] else 1
            self.assertEqual(pair["relative"], dict(native=ratio, before=1, current=ratio))

    def test_reject_altered_cases_schedule_work_and_prior(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before_source", "before", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        rows = self.data["rows"]
        for bad in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=bad))
        for arm, field in (("before", "instructions"), ("current", "stos_entries"), ("before", "regions"),
                           ("before", "addresses"), ("before", "pressure_x128"), ("current", "branch_pairs"),
                           ("current", "changes"), ("current", "blocks")):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "64-reg-full" and row["variant"] == arm:
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
