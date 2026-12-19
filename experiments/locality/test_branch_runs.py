"""Validate branch inputs and synthetic crossover records without timing guests."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import branch_runs as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repetitions = [], Counter()
    specs = list(study.cases())
    samples = {s["case"]: study.samples(s) for s in specs}
    for spec, arm in study.stream.crossover(specs):
        name = spec["case"]
        repetitions[name, arm] += 1
        factor = spec["denominator"] + int(spec["form"] == "table")
        ns = repetitions[name, arm] * 100 * (10 - factor)
        if spec["order"] == "random":
            ns *= factor
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=500_000,
                                   **samples[name])
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=17))
        rows.append(row)
    return dict(meta=study.identity(), cpu=2, model="synthetic", kernel="test", rows=rows)


class BranchRuns(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_identical_work_across_frequencies_and_encodings(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "bdb03b581c6f79b0eccdc70add353e1781c6f9245d029172d23eb302f9cfe2a1")
        self.assertEqual(len({s["case"] for s in specs}), 36)
        self.assertEqual(len({s["input_sha256"] for s in specs}), 36)
        self.assertEqual({s["instructions"] for s in specs}, {84_869_548})
        self.assertEqual({s["visits"] for s in specs}, {10_485_760})
        n = 131072
        shift = n * sum(range(80))
        for reg, tab in zip(specs[::2], specs[1::2], strict=True):
            d, order = reg["denominator"], reg["order"]
            raw, checksum, _ = study.fixture(d, order)
            data, packed = raw[:n], raw[n:]
            self.assertEqual(data, bytes((b >> i) & 1 for b in packed for i in range(8)))
            self.assertEqual(data.count(1), n // d)
            self.assertEqual(reg["taken"], 80 * data.count(1))
            for i, spec in enumerate((reg, tab)):
                self.assertEqual(spec["input_sha256"], study.benchmark.sha(bytes([i]) + bytes(4095) + raw))
                self.assertEqual(spec["expected_sha256"], checksum)
            sums = [sum(80 * i + shift for i, bit in enumerate(data, 1) if bit == b) for b in (0, 1)]
            self.assertEqual(checksum, study.benchmark.sha(pack("<QQ", *sums)))
            flips = data.count(b"\0\1") + data.count(b"\1\0")
            self.assertEqual(reg["transitions"], 80 * flips + 79 * (data[0] != data[-1]))
            if order in ("short", "long"):
                width = 4 if order == "short" else 1024
                self.assertEqual(data, b"".join(bytes([b]) * width for b in data[::width]))
            elif order == "sorted":
                self.assertEqual(flips, 1)
            elif order in ("alternating", "periodic"):
                period = d * (1 if order == "alternating" else 4)
                self.assertEqual(data, data[:period] * (n // period))

    def test_exact_sampling_and_paired_ratios(self):
        order = defaultdict(list)
        for row in self.data["rows"]:
            order[row["case"]].append(row["variant"])
        for labels in order.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", return_value=100):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (36, 648))
        self.assertEqual(result["cases"][0]["native_ns"], 5600)
        for spec in result["cases"]:
            self.assertEqual((spec["blocks"], spec["branch_pairs"], spec["periodic_changes"]), (20714, 15500, 17))
            counts = (164, 4) if spec["form"] == "register" else (5099, 32)
            self.assertEqual((spec["addresses"], spec["regions"]), counts)
        self.assertEqual([r["changes"] for r in result["cases"][:12:2]], [2825, 2896, 2609, 2835, 2871, 479])
        self.assertEqual(len(result["comparisons"]), 6)
        self.assertEqual(len(result["median_ratios"]), 5)
        for ratio in result["median_ratios"].values():
            self.assertEqual(ratio, dict(native=4.5, before=1, current=1))

    def test_price_only_unexplained_changes(self):
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda inputs, _: inputs["changes"]):
            result = study.score(self.data)
        for case in result["cases"]:
            self.assertEqual(case["before_ns"], case["changes"])
            self.assertEqual(case["current_ns"], case["changes"] - 17)

    def test_reject_drift_in_identity_work_and_schedule(self):
        for arm, field, changed in (("meta", "before", ""), ("meta", "current_source", ""),
                                    ("meta", "binary_sha256", ""), ("meta", "cases_sha256", ""),
                                    ("meta", "source_sha256", ""), ("native", "cpu_ns", True),
                                    ("before", "instructions", 1), ("current", "movs_entries", 1),
                                    ("current", "variant", "before")):
            data = deepcopy(self.data)
            row = data["meta"] if arm == "meta" else next(r for r in data["rows"] if r["variant"] == arm)
            row[field] = changed
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
        data = deepcopy(self.data)
        data["rows"].pop()
        with self.assertRaises(ValueError):
            study.score(data)
        data = deepcopy(self.data)
        current = next(r for r in data["rows"] if r["variant"] == "current")
        current["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)

    def test_reject_even_consistent_wrong_samples_or_capability(self):
        for arm, field in (("before", "addresses"), ("before", "changes"), ("current", "branch_pairs"),
                           ("current", "periodic_changes"), ("current", "version"), ("before", "version")):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["variant"] == arm:
                    activity = row["activity"]
                    if field == "periodic_changes":
                        activity[field] = activity["changes"] + 1
                    elif field != "version":
                        activity[field] += 1
                    elif arm == "current":
                        del activity["periodic_changes"], activity["write_evictions"]
                        del activity["load_delay_x4"], activity["overlapped_divides"], activity["bounded_hops"]
                        activity["version"] = 1
                    else:
                        activity.update(version=2, overlapped_divides=0, bounded_hops=0, load_delay_x4=0, write_evictions=0, periodic_changes=0)
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
