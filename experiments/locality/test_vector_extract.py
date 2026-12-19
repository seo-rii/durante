"""Independent endpoint, work, and crossover checks for SIMD extraction."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import vector_extract as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    reps, rows = Counter(), []
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        factor = study.FORMS.index(spec["form"]) + 1
        ns = reps[name, arm] * 100 * factor
        row = dict(case=name, arm="native" if arm == "native" else "v15", variant=arm, cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), **activity_v2(), **study.samples(),
                                   pressure_x128=100_000 * (factor if arm == "current" else 1))
        rows.append(row)
    return dict(meta=study.identity(), cpu=4, kernel="test", model="synthetic", rows=rows)


class VectorExtract(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def setUp(self):
        # Synthetic prices only. No model estimate or native speed assumption.
        pricing = mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"])
        self.addCleanup(pricing.stop)
        pricing.start()

    def test_registration_and_signed_reductions(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "1f905a64ed50552f6a28fbe65a60d3fb040e7753e99a99082fb89883a490f75c")
        self.assertEqual({s["case"] for s in specs}, set(study.BINARIES))
        self.assertEqual(len(set(study.BINARIES.values())), 10)
        self.assertEqual({s["instructions"] for s in specs}, {132_168_976})
        minimum = total = bits = 0x7fffffff
        for i in range(1, 4097):
            value = (i * 0x9e3779b1) & 0xffffffff
            minimum = min(minimum, value - 2**32 if value >= 2**31 else value)
            total += value
            bits ^= value
        for spec in specs:
            result = dict(pminsd=minimum, paddd=total, pxor=bits)[spec["operation"]] & 0xffffffff
            check = dict(integer=2 * 4096 + 17, loaded=value, cmov=value, reduced=result)[spec["form"]]
            self.assertEqual(spec["check"], check)
            self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<I", result * 5376 & 0xffffffff)))

    def test_inner_exit_and_outer_latch(self):
        self.assertEqual(study.samples(), dict(blocks=32267, branch_pairs=32259, changes=12,
                                               addresses=32256, regions=4))
        end = 5 + study.SPAN
        last = end + (study.ROUNDS - 1) * study.SPAN
        targets = [0, 5, 8, end - 7, end - 6, end - 4, last - 7, last - 5, last - 1, last]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            self.assertEqual(study.samples.__wrapped__(),
                             dict(blocks=10, addresses=3, regions=2, branch_pairs=4, changes=2))

    def test_comparisons_and_six_orders(self):
        by_case = defaultdict(list)
        for row in self.data["rows"]:
            by_case[row["case"]].append(row["variant"])
        for order in by_case.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (10, 180))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(len(result["comparisons"]), 9)
        for pair in result["comparisons"]:
            n = study.FORMS.index(pair["form"]) + 1
            self.assertEqual(pair["over_integer"], dict(before=1, current=n, native=n))
            self.assertEqual(pair["over_cmov"], dict(before=1, current=n / 4, native=n / 4))

    def test_reject_wrong_version_identity_or_work(self):
        rows = self.data["rows"]
        for arm in ("before", "current"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["variant"] == arm:
                    for k in activity_v2():
                        row["activity"].pop(k)
                    row["activity"]["version"] = 1
            with self.subTest(arm=arm), self.assertRaises(ValueError):
                study.score(data)
        for key in ("source_sha256", "binaries_sha256", "before", "current", "cases_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=changed))
        for key in ("instructions", "blocks", "regions", "addresses", "branch_pairs", "changes", "indirect"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "pminsd-cmov" and row["variant"] == "before":
                    target = row if key == "instructions" else row["activity"]
                    target[key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
