"""Verify address maps, sampled outcomes and synthetic lookup crossovers."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import lookup_bias as study
from experiments.locality.test_fixtures import activity_v2


DELAYS = {
    "hot-rare": 0, "hot-frequent": 0, "hot-random": 0, "hot-alternating": 0,
    "sparse-rare": 2_123_392, "sparse-frequent": 2_123_392, "sparse-random": 2_123_392,
    "sparse-alternating": 2_145_280,
}


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        ns = reps[name, arm] * (300 if spec["layout"] == "sparse" else 100)
        if spec["pattern"] == "random":
            ns *= 2
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns * 2)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=500000,
                                   **study.samples(spec["pattern"]))
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=11, load_delay_x4=DELAYS[name]))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=7, rows=rows)


class LookupBias(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_same_lookup_values_and_checksums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "cec465d037f679bad286ec892c67185fcd91d49d40d41e8be38626b83302b090")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 8)
        indices, outcomes = {}, {}
        for spec in specs:
            layout, pattern = spec["layout"], spec["pattern"]
            data, decisions = study.fixture(layout, pattern)
            self.assertEqual((spec["visits"], spec["instructions"]), (6291456, 63373820))
            self.assertEqual(study.benchmark.sha(data), spec["input_sha256"])
            stream = unpack("<65536H", data[4096:])
            slots = 64 if layout == "hot" else 65536
            self.assertEqual(sorted(stream), [i for i in range(slots) for _ in range(65536 // slots)])
            if pattern != "alternating":
                self.assertEqual(stream, indices.setdefault(layout, stream))
            decoded = bytes((i & 63) < data[0] for i in stream)
            self.assertEqual(decoded, decisions)
            self.assertEqual(decoded, outcomes.setdefault(pattern, decoded))
            taken = 96 * decoded.count(1)
            self.assertEqual(spec["taken"], taken)
            right = sum(96 * i + 4560 * 65536 for i, b in enumerate(decoded, 1) if b)
            left = 6291456 * 6291457 // 2 - right
            self.assertEqual(study.benchmark.sha(pack("<QQ", left, right)), spec["expected_sha256"])
        self.assertEqual(outcomes["alternating"], b"\1\0" * 32768)
        self.assertEqual({p: d.count(1) for p, d in outcomes.items()},
                         dict(rare=1024, frequent=64512, random=32768, alternating=32768))

    def test_sampled_reads_and_long_local_runs(self):
        for pattern, changes in (("rare", 210), ("frequent", 188), ("random", 3032), ("alternating", 3018)):
            self.assertEqual(study.samples(pattern), dict(blocks=15470, branch_pairs=12431, addresses=6085,
                                                          indirect=6085, regions=32, changes=changes))
            if pattern in ("rare", "frequent"):
                self.assertGreater(study.local_runs("hot", pattern), 4000)
            else:
                self.assertEqual(study.local_runs("hot", pattern), 0)
            self.assertLess(study.local_runs("sparse", pattern), 10)

    def test_prior_outcomes_and_current_address(self):
        # The 18th visit qualifies even though it changes the decision.
        # The preceding 17th and following 19th visits do not qualify.
        def count(heads, middle, last):
            data = pack("<4096x3H", 0, middle, last).ljust(4096 + 2 * study.ROWS, b"\0")
            with mock.patch.object(study, "sample_plan", return_value=({}, 0, heads)), \
                    mock.patch.object(study, "fixture", return_value=(data, b"\1\1\0")):
                return study.local_runs("sparse", "rare")

        heads = [0] * 16 + [1, 2, 2]
        self.assertEqual(count(heads[:17], 64, 191), 0)
        self.assertEqual(count(heads[:18], 64, 191), 1)
        self.assertEqual(count(heads, 64, 191), 1)
        self.assertEqual(count(heads, 128, 191), 0)
        self.assertEqual(count(heads, 64, 193), 0)

    def test_load_delay_thresholds_and_page_reuse(self):
        self.assertEqual({s["case"]: study.load_delay_x4(s["layout"], s["pattern"]) for s in study.cases()},
                         DELAYS)
        delay = study.cold_delay_x4
        self.assertEqual(delay([0, 524288, 0]), 0)
        self.assertEqual(delay([0, 32767, 32767 + 524288]), 0)
        for distance, units in ((524287, 0), (524288, 128), (1048575, 128), (1048576, 256),
                                (4194303, 256), (4194304, 512)):
            self.assertEqual(delay([0, 32768, 32768 + distance]), units)
        # All five pages share a set. Touching page 0 again evicts page
        # 64 on the next insertion, but the alternate table still holds it.
        self.assertEqual(delay(i * 64 * 4096 for i in (0, 1, 2, 3, 0, 4, 1)), 256)

    def test_reject_wrong_or_legacy_delay(self):
        for name, arm, value in (("hot-rare", "current", 1), ("sparse-random", "current", 0),
                                 ("sparse-random", "current", 2_126_208),
                                 ("sparse-alternating", "current", 2_123_392), ("hot-rare", "before", 0)):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == name and row["variant"] == arm:
                    row["activity"]["load_delay_x4"] = value
            with self.subTest(case=name, arm=arm), self.assertRaises(ValueError):
                study.score(data)

    def test_six_orders_and_paired_ratios(self):
        labels = defaultdict(list)
        for row in self.data["rows"]:
            labels[row["case"]].append(row["variant"])
        for order in labels.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (8, 144))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual({row["case"]: row["load_delay_x4"] for row in result["cases"]}, DELAYS)
        for row in result["cases"]:
            self.assertEqual(row["before_ns"], row["changes"])
            self.assertEqual(row["current_ns"], row["changes"] - 11)
        self.assertEqual([c["random_over_rare"]["native"] for c in result["comparisons"]], [2, 2])
        self.assertEqual([c["sparse_over_hot"]["native"] for c in result["matched"]], [3] * 4)

    def test_reject_changed_identity_schedule_and_raw_counts(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        rows = self.data["rows"]
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=[rows[1], rows[0], *rows[2:]]))
        for field in ("instructions", "movs_entries", "addresses", "regions", "indirect", "changes", "branch_pairs"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "hot-rare" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
