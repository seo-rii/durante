"""Check hidden-address controls without native timings or a measurement package."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import indirect_base as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for s, arm in study.stream.crossover(study.cases()):
        name = s["case"]
        reps[name, arm] += 1
        ns = 100 * reps[name, arm] * (study.FORMS.index(s["form"]) + 1)
        if s["words"] == max(study.WORDS) and s["order"] == "random":
            ns *= 3
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(s))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=600_000,
                                   **study.samples(s["form"]))
            if arm == "current":
                row["activity"].update(activity_v2(), pressure_x128=600_000 + s["far_hops"])
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class IndirectBase(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_equal_work_and_expected_results(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "7cdf3551311702a7c182703a0852ffdb4355e50a03fad94727a0785563565460")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 16)
        self.assertEqual({s["instructions"] for s in specs}, {165_675_046})
        for s in specs:
            form, words, order = s["form"], s["words"], s["order"]
            arg = study.stdin(form, words, order)
            selector, mask, multiplier, mix = unpack("<IIII", arg)
            self.assertEqual((selector, mask), (study.FORMS.index(form), words - 1))
            self.assertEqual(s["input_sha256"], study.benchmark.sha(arg))
            self.assertEqual(multiplier & 1, 1)
            self.assertIn(mix, (0, 0xffffffff))
            last = {(2048, "linear"): 2047, (2048, "random"): 1661,
                    (1048576, "linear"): 1048575, (1048576, "random"): 574077}
            output = pack("<QQQ", (1 << 22) * mask, 0, last[words, order])
            self.assertEqual(s["expected_sha256"], study.benchmark.sha(output))

    def test_permutation_and_involution(self):
        for words, order in product((64, 2048), study.ORDERS):
            indices = [study.index(i, words, order) for i in range(words)]
            self.assertEqual(sorted(indices), list(range(words)))
            self.assertEqual(indices == sorted(indices), order == "linear")
            table = [i ^ (words - 1) for i in range(words)]
            self.assertEqual([table[table[i]] for i in indices], indices)
            self.assertEqual(study.answer(words, order, words),
                             pack("<QQQ", sum(table[i] for i in indices), 0, indices[-1]))
        with self.assertRaises(ValueError):
            study.answer(2048, "linear", 2049)

    def test_sampled_blocks_and_distances(self):
        for form in study.FORMS:
            self.assertEqual(study.samples(form), dict(blocks=40458, branch_pairs=22176, changes=0,
                             addresses=20641, regions=1, indirect=41282 if form == "second" else 20641))
        self.assertEqual([study.far_hops(w, k) for w, k in product(study.WORDS, study.ORDERS)],
                         [0, 0, 7, 20478])

    def test_crossover_and_ratios(self):
        arms = defaultdict(list)
        for r in self.data["rows"]:
            arms[r["case"]].append(r["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (16, 288))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(result["comparisons"][0]["random_over_linear"], dict(native=1, before=1, current=1))
        self.assertEqual(result["comparisons"][1]["random_over_linear"],
                         dict(native=3, before=1, current=620478 / 600007))
        self.assertEqual(result["footprints"][3]["large_over_small"],
                         dict(native=3, before=1, current=620478 / 600000))
        self.assertEqual(result["matched"][3]["second_over_keep"], dict(native=4, before=1, current=1))

    def test_reject_changed_metadata_order_or_samples(self):
        for key in ("binary_sha256", "source_sha256", "cases_sha256", "current", "before"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        for field, value in (("cpu_ns", 0), ("variant", "before"), ("instructions", 1), ("stos_entries", 1)):
            data = deepcopy(self.data)
            next(r for r in data["rows"] if r["variant"] == "current")[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
        for field in ("indirect", "branch_pairs", "regions", "pressure_x128", "version"):
            data = deepcopy(self.data)
            for r in data["rows"]:
                if r["variant"] == "before" and r["case"] == "base-1048576-random":
                    r["activity"][field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
