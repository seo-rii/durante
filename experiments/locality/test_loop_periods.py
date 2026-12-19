"""Check trip counts, pairing and archive validation with synthetic timings."""
from collections import Counter, defaultdict
from itertools import permutations
from struct import iter_unpack
from unittest import TestCase, mock

from experiments.locality import loop_periods as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repetitions = [], defaultdict(int)
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repetitions[name, arm] += 1
        shuffle = spec["period"] // 8 + int(spec["op"] == "popcnt")
        multiplier = {"paired": 1, "equal": 2, "shuffled": shuffle}[spec["order"]]
        # Unequal baseline costs make pooled timing ratios differ from
        # the median of the four paired ratios.
        ns = repetitions[name, arm] * 100 * (6 - shuffle) * multiplier
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, blocks=100, branch_pairs=80)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            if arm == "current":
                row["activity"].update(activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class Periods(TestCase):
    def test_registered_tables_and_counts(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "c31880830b75a1c3cdf9c666955630ec2fb34feb9e62771a77134e1dc9a0cf25")
        self.assertEqual(len({s["case"] for s in specs}), 12)
        first = {}
        for spec in specs:
            period, order = spec["period"], spec["order"]
            rows = study.tables(period)[order]
            x, y = zip(*iter_unpack("<II", rows))
            self.assertEqual(x, first.setdefault(period, x))
            copies = 1024 if period == 16 else 512
            self.assertEqual(Counter(x), {n: copies for n in range(2, period - 1)})
            self.assertEqual(Counter(x), Counter(y))
            self.assertEqual(x == y, order == "equal")
            self.assertEqual(all(a + b == period for a, b in zip(x, y)), order == "paired")
            self.assertEqual(spec["iterations"], spec["rounds"] * (sum(x) + sum(y)))
            self.assertEqual(spec["iterations"], 24_707_072)
            self.assertEqual(spec["instructions"], {16: 138_977_754, 32: 131_256_538}[period])
            self.assertEqual(study.benchmark.sha(rows), spec["table_sha256"])
            self.assertEqual(spec["expected_sha256"], study.benchmark.sha(b""))

    def test_only_one_table_may_change_per_group(self):
        templates = {}
        study.check_image(templates, "alu", b"codeABtail", b"AB")
        study.check_image(templates, "alu", b"codeBAtail", b"BA")
        study.check_image(templates, "popcnt", b"otherABtail", b"AB")
        for image in (b"codetail", b"codeABABtail", b"moreABtail", b"codeABmore"):
            with self.subTest(image=image), self.assertRaises(ValueError):
                study.check_image(templates, "alu", image, b"AB")

    def test_pair_first_then_take_median_across_groups(self):
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", return_value=100):
            result = study.score(data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 1400)
        self.assertEqual([r["shuffled_over_paired"]["native"] for r in result["comparisons"]], [2, 3, 4, 5])
        expected = {"shuffled_over_paired": 3.5, "equal_over_paired": 2, "shuffled_over_equal": 1.75}
        for key, ratio in expected.items():
            self.assertEqual(result["median_ratios"][key], dict(native=ratio, before=1, current=1))

    def test_raw_successors_must_survive_the_change_in_estimates(self):
        data = synthetic()
        for row in data["rows"]:
            if row["variant"] != "native":
                row["activity"]["changes"] = 20
            if row["variant"] == "current":
                row["activity"]["periodic_changes"] = 12
        result = study.score(data)
        for row in result["cases"]:
            self.assertEqual((row["before_changes"], row["current_changes"], row["periodic_changes"]),
                             (20, 20, 12))
            self.assertGreater(row["before_ns"], row["current_ns"])
        for row in data["rows"]:
            if row["variant"] == "before":
                row["activity"]["changes"] = 19
        with self.assertRaisesRegex(ValueError, "raw successor counts"):
            study.score(data)

    def test_reject_changed_capture_or_work(self):
        for arm, key, changed in (("meta", "before", "0" * 64), ("meta", "current_source", "0" * 40),
                                  ("meta", "binaries_sha256", ""), ("native", "cpu_ns", False),
                                  ("before", "instructions", 1), ("current", "variant", "before"),
                                  ("current", "movs_entries", 1)):
            data = synthetic()
            row = data["meta"] if arm == "meta" else next(r for r in data["rows"] if r["variant"] == arm)
            row[key] = changed
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)
        data = synthetic()
        data["rows"].pop()
        with self.assertRaises(ValueError):
            study.score(data)
        data = synthetic()
        for row in data["rows"]:
            if row["variant"] == "current":
                row["activity"]["divides"] = 1
        with self.assertRaisesRegex(ValueError, "unexpected loop activity"):
            study.score(data)
