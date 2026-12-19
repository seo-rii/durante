"""Check the interleaved guest, order and sample oracle without timing gates."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import hop_interleave as study
from experiments.locality.test_fixtures import activity_v2


def synthetic(window="two_way"):
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        ns = 1000 * repeats[name, arm] * (2 if spec["layout"] == "clash" else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            raw, bounds = study.samples(spec["profile"], spec["chunk"])
            key = "before" if arm == "before" else spec["layout"] if window == "direct" else "apart"
            n = bounds[key]
            delay = 2 * n
            if arm == "current" and key == "apart" and "line_probe" in bounds:
                delay = bounds["line_probe"]["two_way_x4"]
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(version=1, serial_pairs=raw["serial_pairs"], serial_far=raw["serial_far"],
                                   parallel_pairs=0, parallel_far=0)
            row["rep_locality"] = dict(dict.fromkeys(study.model.native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict({k: raw.get(k, 0) for k in study.model.native.ACTIVITY},
                                   excess_x4=16 * raw["addresses"], pressure_x128=500000,
                                   **activity_v2(write_evictions=raw["write_evictions"], bounded_hops=n,
                                                 load_delay_x4=delay))
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, kernel="test", model="synthetic", rows=rows)


class HopInterleave(TestCase):
    def test_layout_identity_and_work(self):
        specs = list(study.cases())
        self.assertEqual(len(specs), 32)
        self.assertEqual(study.model.fingerprint(specs),
                         "119c537b21e7ce6c7e0f593c2e081808ca2e05b707e0f38265a318c2cf03bb3d")
        self.assertEqual(len(set(study.BINARIES.values())), 2)

        def slot(pc):
            return (pc * 0x9e3779b97f4a7c15) % (1 << 64) >> 60

        self.assertEqual(slot(208), slot(study.SECOND_PC["clash"]))
        self.assertNotEqual(slot(208), slot(study.SECOND_PC["apart"]))
        for left, right in zip(*[iter(specs)] * 2):
            self.assertEqual({left["layout"], right["layout"]}, {"apart", "clash"})
            for field in ("profile", "chunk", "instructions", "input_sha256", "expected_sha256"):
                self.assertEqual(left[field], right[field])
            raw = study.stdin(left["profile"], left["chunk"])
            self.assertEqual(study.benchmark.sha(raw), left["input_sha256"])
            a, f, delta, b, g, step, offset, chunk, rounds = unpack("<9I", raw)
            visits = chunk * rounds
            self.assertEqual(visits, 4194303)
            self.assertEqual(offset, 0 if left["profile"] == "shared" else 16777216)
            self.assertEqual(left["instructions"], 13 + 8 * (a + 1) + 6 + 8 * (b + 1) + 9
                             + rounds * (2 * (2 + 4 * chunk) + 2) + 12)
            ends = [study.index_at(chain, visits) for chain in ((a, f, delta), (b, g, step))]
            output = pack("<4I", *ends, 12582909, 20971515)
            self.assertEqual(study.benchmark.sha(output), left["expected_sha256"])

    def test_affine_series_and_sample_receipts(self):
        for a, b, _ in study.PROFILES.values():
            for chain in (a, b):
                mask, factor, increment = chain
                index = 0
                for visit in range(512):
                    self.assertEqual(study.index_at(chain, visit), index)
                    index = (factor * index + increment) & mask
        # Four pilot receipts. Both rotation layouts have the same reads,
        # while moving the second array changes how many pages are seen.
        for profile, chunk, layout, counts in (
                ("near", 69, "apart", (8296, 8231, 236, 8195, 4, 0, 8077, 4053, 4050)),
                ("shared", 69, "apart", (10333, 10269, 218, 8194, 8, 0, 8084, 8084, 8078)),
                ("mixed", 15709, "apart", (16380, 16375, 2, 8177, 2582, 3, 8176, 8176, 4423)),
                ("mixed", 69, "clash", (16470, 16411, 276, 8186, 2601, 2, 8045, 8045, 644))):
            raw, bounds = study.samples(profile, chunk)
            self.assertEqual((raw["blocks"], raw["branch_pairs"], raw["changes"], raw["addresses"], raw["regions"],
                              raw["write_evictions"], raw["serial_pairs"], raw["serial_far"], bounds[layout]), counts)
        shared, separate = (study.samples(p, 69)[0] for p in ("shared", "rotate"))
        self.assertEqual(dict(shared, regions=16), separate)
        fast = study.samples("mixed", 69)[1]
        mid = study.samples("mixed", 15709)[1]
        self.assertEqual((fast["before"], fast["apart_gap8"], fast["apart"]), (644, 4254, 4333))
        self.assertEqual((mid["before"], mid["apart_gap8"], mid["apart"]), (3658, 3658, 4423))

    def test_shared_line_ownership(self):
        # Both rings start at node four. No two of their relative line
        # offsets alias one another, including across unsigned wraparound.
        offsets = [((node - 4) << 18) % (1 << 64) >> 6 for node in range(8)]
        self.assertEqual(len({x * 0x9e3779b97f4a7c15 % (1 << 64) >> 57 for x in offsets}), 8)
        raw, bounds = study.samples("shared", 23)
        self.assertEqual((raw["serial_far"], bounds["clash"], bounds["apart"]), (7854, 1045, 7848))
        self.assertEqual(bounds["line_probe"], dict(cross_site_matches=3978, tagged_x4=882336,
                                                     untagged_x4=92416, two_way_x4=158272))
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for row in data["rows"]:
            if row["case"] == "hop-shared-23-apart" and row["variant"] == "current":
                row["activity"]["load_delay_x4"] = bounds["line_probe"]["untagged_x4"]
        with self.assertRaisesRegex(ValueError, "wrong shared line delay"):
            study.score(data)

    def test_gaps_warmup_and_long_hops(self):
        alternation = [(i, i % 2, 68) for i in range(10)]
        self.assertEqual(study.bounded(alternation, separate=False, gap=256), 0)
        self.assertEqual(study.bounded(alternation, separate=True, gap=256), 4)
        for gap in (8, 256):
            start = [(i, 0, 64) for i in range(3)]
            for t, count in ((gap + 2, 1), (gap + 3, 0)):
                self.assertEqual(study.bounded(start + [(t, 0, 68)], separate=True, gap=gap), count)
        distances = [1 << 23] + [68] * 8
        self.assertEqual(study.bounded([(i, 0, d) for i, d in enumerate(distances)], separate=True, gap=256), 1)
        for profile in study.PROFILES:
            self.assertEqual(len(set(study.samples(profile, 1398101)[1].values())), 1)

    def test_six_orders_and_both_window_choices(self):
        with mock.patch.multiple(study.model, NEW_SOURCE=study.BEFORE, NEW_CLIENT=study.BEFORE_CLIENT):
            with mock.patch.object(study.stream, "measure") as measure:
                with self.assertRaisesRegex(ValueError, "two distinct clients"):
                    study.capture(None, None, {})
                measure.assert_not_called()
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with self.assertRaisesRegex(ValueError, "wrong current bounded hops"):
            study.score(synthetic(window="direct"))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 32, 576))
        self.assertEqual(len(result["comparisons"]), 16)
        for comparison in result["comparisons"]:
            ratio = comparison["clash_over_apart"]
            self.assertEqual((ratio["native"], ratio["before"]), (2, 1))
            self.assertEqual(ratio["absolute_ratio_error"]["before"], 0.5)
        self.assertEqual([item["short_over_long"]["native"] for item in result["matched"]], [1] * 10)

    def test_reject_bad_identity_order_and_measurements(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for key in ("source_sha256", "cases_sha256", "binary_sha256", "current", "before_source"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{key: None})))
        for rows in (data["rows"][:-1], data["rows"][::-1]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=rows))
        for i, field in enumerate(("instructions", "movs_bytes", "blocks", "serial_pairs", "serial_far",
                                   "parallel_pairs", "changes", "addresses", "regions", "branch_pairs",
                                   "pressure_x128", "excess_x4", "bounded_hops")):
            arm = ("before", "current")[i % 2]
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "hop-near-69-apart" and row["variant"] == arm:
                    target = row if field in row else row["locality"] if field in row["locality"] else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        for row in data["rows"]:
            if row["variant"] == "current" and row["case"] == "hop-near-69-apart":
                row["activity"]["bounded_hops"] = row["locality"]["serial_far"] + 1
        with self.assertRaises(ValueError):
            study.score(data)
