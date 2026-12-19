"""Check recursive work and order independently of the forest generator."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import tree_visits as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        ns = reps[name, arm] * (100 if spec["shape"] == "irregular" else 200)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=400_000,
                                   **study.samples(spec["depth"], spec["shape"]))
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=5))
        rows.append(row)
    return dict(meta=study.identity(), cpu=3, model="synthetic", kernel="test", rows=rows)


class TreeVisits(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_balanced_and_irregular_have_identical_work(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "9f6130ed83527c571e6158450a2ce9e5464f3e2949a68b84fd37340d319ffdf4")
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 12)
        for depth in study.DEPTHS:
            pair = [s for s in specs if s["depth"] == depth]
            for key in ("nodes", "leaves", "roots", "visits", "loads", "instructions"):
                self.assertEqual(pair[0][key], pair[1][key])
            regular, irregular = (study.fixture(depth, s["shape"])[0] for s in pair)
            self.assertEqual(regular.replace(b"\0", b""), irregular.replace(b"\0", b""))
            for raw, spec in zip((regular, irregular), pair):
                self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
                mask = bytes(map(bool, raw))
                period = (1 << (depth + 1)) - 1 if spec["shape"] == "balanced" else len(raw)
                self.assertEqual((mask + mask).find(mask, 1), period)
                n, splits = len(raw), raw.count(0)
                self.assertEqual(n - splits, 32768)
                self.assertEqual(spec["loads"], 64 * (2 * n + splits))
                self.assertEqual(spec["instructions"], 23 + 64 * (4 + 4 * spec["roots"] + 7 * n + 5 * splits))

    def test_postorder_hash_and_depth_from_explicit_stack(self):
        for spec in study.cases():
            raw = study.fixture(spec["depth"], spec["shape"])[0]
            stack, roots = [], []
            digest, height = 0, 0
            for value in raw:
                if not value:
                    stack.append(None)
                    continue
                height = max(height, len(stack))
                while True:
                    digest = (digest * 9 + value) & ((1 << 64) - 1)
                    if not stack:
                        roots.append(value)
                        break
                    if stack[-1] is None:
                        stack[-1] = value
                        break
                    value += stack.pop()
            self.assertFalse(stack)
            self.assertEqual(len(roots), spec["roots"])
            self.assertEqual(height, spec["max_depth"])
            self.assertEqual(height == spec["depth"], spec["shape"] == "balanced")
            self.assertEqual(64 * sum(roots), 264_240_576)
            factor = pow(9, len(raw), 1 << 64)
            final = digest * sum(factor**i for i in range(64)) % (1 << 64)
            self.assertEqual(study.benchmark.sha(pack("<QQ", 264_240_576, final)), spec["expected_sha256"])

    def test_sampled_calls_returns_and_loop_boundaries(self):
        # The first perfect tree has entry ordinals 13,18,23,32,46,51,60.
        # Its root caller tests for another tree at ordinals 77..79.
        end = 12 + 8192 * 68
        tail = 11 + 64 * (4 + 8192 * 68)
        targets = [0, 11, 12, 13, 16, 17, 18, 23, 26, 27, 30, 32, 39, 46, 51, 60, 77, 79, 80, 81,
                   end - 1, end, end + 2, tail - 1, tail]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            actual = study.samples.__wrapped__(2, "balanced")
        self.assertEqual(actual, dict(blocks=25, addresses=10, regions=1, branch_pairs=12, changes=6))
        samples = [study.samples(s["depth"], s["shape"]) for s in study.cases()]
        self.assertEqual(study.model.fingerprint(samples),
                         "e3d917ae6a232e68439c578e6dfb8f7a53cbd855d278c660042af0e8d22fc940")

    def test_all_six_orders_and_median_without_predictor_assumptions(self):
        variants = defaultdict(list)
        for row in self.data["rows"]:
            variants[row["case"]].append(row["variant"])
        for seq in variants.values():
            self.assertCountEqual(zip(*[iter(seq)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, prices: work["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual([r["irregular_over_balanced"]["native"] for r in result["comparisons"]], [0.5] * 6)
        for case in result["cases"]:
            self.assertEqual(case["native_ns"], 350 if case["shape"] == "irregular" else 700)
            self.assertEqual(case["before_ns"], case["changes"])
            self.assertEqual(case["current_ns"] + 5, case["changes"])

    def test_reject_altered_work_samples_or_order(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        rows = self.data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=changed))
        for field in ("instructions", "blocks", "changes", "addresses", "branch_pairs", "write_evictions"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "irregular-4" and row["variant"] == "current":
                    target = row if field == "instructions" else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
