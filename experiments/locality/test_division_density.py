"""Check the divide streams, block partition and crossover with synthetic data."""
from collections import defaultdict
from itertools import permutations, product
from struct import unpack
from unittest import TestCase, mock

from experiments.locality import division_density as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], defaultdict(int)
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        chain = spec["mode"] == "chain"
        ns = 100 * spec["width"] * (2 if chain else 1) * repeats[name, arm]
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            counts = study.samples(spec["width"], spec["layout"])
            price = (300 if arm == "before" else 400) if chain else 100
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=price, **counts)
            if arm == "current":
                row["activity"].update(activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", cpu=3, kernel="test", rows=rows)


class DivisionDensity(TestCase):
    def test_registered_equal_work_and_output(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "98e4d078c1ee08d55b54c983a1f369c2009dfa672432890ba8304906e7cf025b")
        self.assertCountEqual(((s["width"], s["layout"], s["mode"]) for s in specs),
                              product((1, 2, 3, 4, 6, 8, 12, 16), ("self", "tail"), ("free", "chain")))
        for s in specs:
            body = 6 * s["width"] + 3 * (s["width"] - 1) + 1
            self.assertEqual(s["block_instructions"], body + (2 if s["layout"] == "self" else 0))
            self.assertLessEqual(s["block_instructions"], 255)
            self.assertEqual(2 * s["width"] * s["trips"], s["divides"])
            self.assertEqual(24 + 2 * (body + 2) * s["trips"], s["instructions"])
            self.assertEqual((s["divides"], s["instructions"]), (12582912, 113246232))
            self.assertEqual(s["expected_sha256"], study.benchmark.sha(study.answer(study.STEPS)))

    def test_both_feedback_registers_produce_the_independent_dividends(self):
        for spec in list(study.cases())[:2]:
            flags = study.flags(spec)
            totals = [0, 0]
            for index, seed in enumerate((flags["Q"], flags["R"])):
                offset, previous = flags["FIRST"] - seed, seed
                for i in range(1, 98):
                    value = offset + (previous if flags["CHAIN"] else seed)
                    result = divmod(value, flags["BASE"])
                    self.assertEqual(result, (study.Q + i, study.R + i))
                    previous = result[index]
                    offset += flags["STEP"]
                    for j in (0, 1):
                        totals[j] += result[j]
            self.assertEqual(tuple(totals), unpack("<QQ", study.answer(97)))
        last = study.FIRST + (study.STEPS - 1) * (study.BASE + 1)
        self.assertLess(last, 1 << 63)
        self.assertEqual(divmod(last, study.BASE), (study.Q + study.STEPS, study.R + study.STEPS))

    def test_baseline_cap_and_separate_branch_tail(self):
        for width, direct, tail, pairs in ((1, 24548, 21504, 6136), (3, 24945, 49137, 2003),
                                           (16, 4713, 9300, 383)):
            self.assertEqual(study.samples(width, "self"), dict(blocks=27643, branch_pairs=27640, divides=direct))
            self.assertEqual(study.samples(width, "tail"), dict(blocks=27643, branch_pairs=pairs, divides=tail))

    def test_all_six_orders_and_paired_ratios(self):
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for sequence in orders.values():
            self.assertCountEqual(zip(*[iter(sequence)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda x, _: x["pressure_x128"]):
            result = study.score(data)
        self.assertEqual((result["inputs"], result["launches"]), (32, 576))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(len(result["comparisons"]), 16)
        for row in result["comparisons"]:
            self.assertEqual(row["chain_over_free"], dict(native=2, before=3, current=4))
            for mode in ("chain", "free"):
                self.assertEqual(row[mode + "_over_three"], dict(native=row["width"] / 3, before=1, current=1))

    def test_reject_pin_schedule_work_or_activity_changes(self):
        for arm, key, value in (("meta", "current", ""), ("meta", "before_source", ""),
                                ("meta", "source_sha256", ""), ("meta", "binaries_sha256", ""),
                                ("meta", "cases_sha256", ""), ("native", "cpu_ns", False),
                                ("current", "instructions", 1), ("before", "movs_entries", 1),
                                ("current", "variant", "before")):
            data = synthetic()
            row = data["meta"] if arm == "meta" else next(r for r in data["rows"] if r["variant"] == arm)
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
        for arm, key, value in (("before", "divides", 4716), ("current", "branch_pairs", 2),
                                ("current", "periodic_changes", 1), ("current", "divides", 0)):
            data = synthetic()
            for row in data["rows"]:
                if row["case"] == "self-free-16" and row["variant"] == arm:
                    row["activity"][key] = value
                    if key == "periodic_changes":
                        row["activity"]["changes"] = 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
        data = synthetic()
        data["rows"].pop()
        with self.assertRaises(ValueError):
            study.score(data)
