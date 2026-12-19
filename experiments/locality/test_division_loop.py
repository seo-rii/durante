"""Check the digit oracle and the crossover without running any executables."""
from collections import defaultdict
from itertools import permutations, product
from struct import iter_unpack
from unittest import TestCase, mock

from experiments.locality import division_loop as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, counts = [], defaultdict(int)
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        counts[name, arm] += 1
        ns = counts[name, arm] * (200 if spec["target"] == "eax" else 100)
        if spec["order"] == "random":
            ns *= 3
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, blocks=100, divides=60)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            if arm == "current":
                row["activity"].update(activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class DivisionLoop(TestCase):
    def test_registered_work_and_loop_termination(self):
        specs = list(study.cases())
        self.assertEqual(len({r["case"] for r in specs}), 40)
        self.assertEqual(study.model.fingerprint(specs),
                         "a89decc0d63b2ab8679753f307bb2a0d547ac420f721dcc3661f55f4fcacc7cd")
        for base, order in product((2, 5), study.ORDERS):
            raw, digits = study.table(base, order)
            rows = list(iter_unpack("<II", raw))
            self.assertEqual(len(rows), 16384)
            self.assertEqual(sum(n for _, n in rows), digits)
            for value, n in set(rows):
                self.assertTrue(0 < value < 2**31)
                for _ in range(n):
                    self.assertGreater(value, 0)
                    value //= base
                self.assertEqual(value, 0)
            if order == "grouped":
                self.assertEqual(rows, sorted(iter_unpack("<II", study.table(base, "random")[0])))
            variants = [s for s in specs if (s["base"], s["order"]) == (base, order)]
            self.assertCountEqual(((s["signed"], s["target"]) for s in variants), product((0, 1), ("eax", "ecx")))
            passes = 32 if base == 2 else 64
            for spec in variants:
                self.assertEqual(spec["divides"], passes * digits)
                self.assertEqual(spec["instructions"], 8 + passes * (4 + 131072 + 5 * digits))

    def test_all_six_orders_and_equal_work_comparisons(self):
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for sequence in orders.values():
            self.assertCountEqual(zip(*[iter(sequence)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", return_value=100):
            result = study.score(data)
        self.assertEqual((result["inputs"], result["launches"]), (40, 720))
        self.assertEqual(result["cases"][0]["native_ns"], 2100)
        self.assertEqual(len(result["median_ratios"]), 7)
        for key, ratios in result["median_ratios"].items():
            self.assertEqual(ratios["native"], 2 if key.startswith("eax_over_ecx") else 3)

    def test_rejects_changed_identity_timing_and_work(self):
        for target, field, value in (("meta", "before", "0" * 64), ("meta", "current", "1" * 64),
                                     ("meta", "binaries_sha256", ""), ("meta", "aslr_disabled", 1),
                                     ("native", "cpu_ns", True), ("before", "arm", "v14"),
                                     ("current", "instructions", 1), ("before", "movs_entries", 1),
                                     ("current", "variant", "before")):
            data = synthetic()
            row = data["meta"] if target == "meta" else next(r for r in data["rows"] if r["variant"] == target)
            row[field] = value
            with self.subTest(target=target, field=field), self.assertRaises(ValueError):
                study.score(data)
        data = synthetic()
        data["rows"].pop()
        with self.assertRaises(ValueError):
            study.score(data)

    def test_rejects_drift_and_missing_divisions(self):
        for all_runs in (True, False):
            data = synthetic()
            for row in data["rows"]:
                if row["case"] == "2-0-random-eax" and row["variant"] == "current":
                    row["activity"]["divides"] = 0
                    if not all_runs:
                        break
            reason = "unexpected division" if all_runs else "unstable loop"
            with self.assertRaisesRegex(ValueError, reason):
                study.score(data)
