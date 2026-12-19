"""Regression tests for the native panel and its conservative error bound."""
import copy
import itertools
import random
import unittest

from experiments.locality.score_native import (
    ACTIVITY, BASE, COUNTERS, HERE, activity, all_features, conflicts, external_scores, features,
    forecast, load, metric, paired_cost, price_conflicts, score,
)


def sample(name, instructions, cpu_ms):
    return dict(case=name, instructions=instructions, movs_bytes=0, stos_bytes=0,
                arm="v15", cpu_ns=1, wall_ns=2, locality=dict.fromkeys(COUNTERS, 0) | {"version": 1},
                panel="expanded", problem=name, gce_samples_ns=[cpu_ms * 1_000_000] * 7)


class NativeScore(unittest.TestCase):
    def test_mixed_native_repeat_counts_preserve_all_readings(self):
        import numpy as np

        rows = [sample(name, i + 1, 100) for i, name in enumerate("abc")]
        rows[0]["gce_samples_ns"].pop()
        rows[1]["gce_samples_ns"].append(111_000_000)
        stats = metric(rows, np.array([90., 111., 100.]), lambda row: row["case"] != "c")
        self.assertEqual((stats["n"], stats["both_limits_stable"]), (2, 1))
        self.assertEqual((stats["false_pass_vs_all"], stats["false_timeout_vs_all"]), (1, 0))
        self.assertEqual((stats["false_timeout_at_110pct"], stats["within_20pct"]), (1, 2))

    def test_fixed_prices_can_conflict_even_when_counts_increase(self):
        a, b = sample("slow", 2, 400), sample("fast", 1, 100)
        self.assertEqual(conflicts([a, b])["minimum_errors"], 0)
        self.assertEqual(price_conflicts([a, b], features)["chains"], [["slow", "fast"]])
        # A new field can break the domination. A difference in JSON key
        # order cannot. Missing startup or negative charges are unsupported.
        def reordered(row):
            values = features(row)
            return dict(reversed(list(values.items()))) if row is a else values

        self.assertEqual(price_conflicts([a, b], reordered), price_conflicts([a, b], features))
        a["movs_bytes"] = 1
        self.assertEqual(price_conflicts([a, b], features)["forced_misses"], 0)
        a["movs_bytes"] = 0
        b["gce_samples_ns"][0] = 108_000_000
        self.assertEqual(price_conflicts([a, b], features)["forced_misses"], 0)
        for inputs in ({"launch": 1, "foo": -1}, {"instructions": 1}):
            with self.assertRaisesRegex(ValueError, "nonnegative"):
                price_conflicts([a], lambda _: inputs)

    def test_linear_conflict_accepts_exact_rounded_limit(self):
        # A needs 91,000,000 ns, exactly twice the maximum of B.
        # Raising A by 1 ns makes their charges incompatible after ceil.
        a, b = sample("a", 2, 130), sample("b", 1, 35)
        self.assertEqual(price_conflicts([a, b], features)["chains"], [])
        a["gce_samples_ns"] = [130_000_001] * 7
        self.assertEqual(price_conflicts([a, b], features)["chains"], [["a", "b"]])
        # The 10 ms floor dominates at 20 ms. Three mutually conflicting
        # bounds can force two misses even with a free startup parameter.
        c = sample("c", 1, 20)
        self.assertEqual(price_conflicts([a, b, c], features)["forced_misses"], 1)
        c["gce_samples_ns"] = [10_000_000] * 7
        result = price_conflicts([a, b, c], features)
        self.assertEqual(result["chains"], [["a", "b", "c"]])
        self.assertEqual(result["forced_misses"], 2)

    def test_only_strict_conflicts_count(self):
        a = sample("slow", 10, 130)
        b = sample("fast", 20, 70)
        # 70% of 130 is exactly 130% of 70. A shared prediction is allowed.
        self.assertEqual(conflicts([a, b])["minimum_errors"], 0)
        a["gce_samples_ns"] = [131_000_000] * 7
        result = conflicts([a, b, sample("other", 25, 70)])
        self.assertEqual(result["minimum_errors"], 1)
        self.assertEqual(result["witness"]["gap_ticks"], 7_000_000)
        a["gce_samples_ns"][4] = 130_000_000
        self.assertEqual(conflicts([a, b])["minimum_errors"], 0)

    def test_chains_and_augmenting_paths(self):
        rows = [sample(str(i), i + 1, ms) for i, ms in enumerate((400, 200, 100))]
        result = conflicts(rows)
        self.assertEqual(result["minimum_errors"], 2)
        self.assertEqual(result["chains"], [["0", "1", "2"]])
        # Choosing a->c greedily would leave no match for b.
        rows = [sample("a", 1, 400), sample("b", 2, 400),
                sample("c", 3, 100), sample("d", 1, 100)]
        self.assertEqual(conflicts(rows)["chains"], [["a", "d"], ["b", "c"]])

    def test_optimum_against_exhaustive_subsets(self):
        # Exhaust independent candidate subsets, including ties and
        # incomparable pairs. The fixture times are in integer ms.
        rng = random.Random(20261212)
        for _ in range(25):
            rows = [sample(str(i), rng.randrange(1, 6), rng.randrange(1, 200)) for i in range(7)]
            for row in rows:
                row["movs_bytes"] = rng.randrange(4)
            edges = []
            for a, b in itertools.permutations(rows, 2):
                ta, tb = (x["gce_samples_ns"][0] // 1_000_000 for x in (a, b))
                if (a["instructions"] <= b["instructions"] and a["movs_bytes"] <= b["movs_bytes"] and
                        min(7 * ta, 10 * ta - 100) > max(13 * tb, 10 * tb + 100)):
                    edges.append((a["case"], b["case"]))
            labels = [r["case"] for r in rows]
            expected = next(k for k in range(len(rows) + 1)
                            if any(all(a in omit or b in omit for a, b in edges)
                                   for omit in itertools.combinations(labels, k)))
            self.assertEqual(conflicts(rows)["minimum_errors"], expected)

    def test_even_sample_thresholds_can_overlap_by_one_twentieth_ns(self):
        a, b = sample("slow", 1, 11), sample("fast", 2, 9)
        a["gce_samples_ns"] = [11_000_003] * 6
        b["gce_samples_ns"] = [9_000_002, 9_000_003] * 3
        # A needs > 9,900,002.70 ns. B allows up to 9,900,002.75 ns.
        self.assertEqual(conflicts([a, b], deadlines=True)["minimum_errors"], 0)
        b["gce_samples_ns"] = [9_000_002] * 6
        self.assertEqual(conflicts([a, b], deadlines=True)["minimum_errors"], 1)

    def test_strict_deadline_equality_and_instability(self):
        a, b = sample("a", 1, 110), sample("b", 2, 90)
        self.assertEqual(conflicts([a, b], deadlines=True)["minimum_errors"], 1)
        a["gce_samples_ns"][1] = 99_000_000
        result = conflicts([a, b], deadlines=True)
        self.assertEqual((result["n"], result["minimum_errors"]), (1, 0))

    def test_floor_and_incomparable_samples(self):
        a, b = sample("slow", 10, 21), sample("fast", 20, 1)
        self.assertEqual(conflicts([a, b])["minimum_errors"], 0)
        self.assertEqual(conflicts([a, b], floor_ms=0)["minimum_errors"], 1)
        a["locality"]["serial_pairs"] = 1
        self.assertEqual(conflicts([a, b], floor_ms=0)["minimum_errors"], 0)
        a["locality"]["serial_far"] = 2
        with self.assertRaisesRegex(ValueError, "more far"):
            features(a)
        a["locality"]["serial_far"] = True
        with self.assertRaisesRegex(ValueError, "invalid work"):
            features(a)

    def test_held_out_time_cannot_change_fit(self):
        rows = [sample("training", 5, 10), sample("unseen", 15, 20)]
        rows[1]["panel"] = "long"
        pred, prices = forecast(rows, BASE, by_problem=False)
        self.assertAlmostEqual(pred[1], 30)
        rows[1]["gce_samples_ns"] = [2**55] * 7
        again, other = forecast(rows, BASE, by_problem=False)
        self.assertEqual(prices, other)
        self.assertEqual(pred[1], again[1])

    def test_additional_counters_can_remove_a_forced_error(self):
        a, b = sample("slow", 10, 131), sample("fast", 20, 70)
        a["activity"] = dict(dict.fromkeys(ACTIVITY, 0), version=1, blocks=1, branch_pairs=1, changes=1)
        b["activity"] = dict(a["activity"], changes=0)
        self.assertEqual(conflicts([a, b])["minimum_errors"], 1)
        self.assertEqual(conflicts([a, b], extract=all_features)["minimum_errors"], 0)
        for k, value in (("version", 2), ("blocks", False), ("branch_pairs", 2), ("changes", 2),
                         ("regions", 1), ("addresses", 2), ("divides", 4), ("indirect", 4),
                         ("excess_x4", 128), ("pressure_x128", 2049), ("blocks", 2**64)):
            with self.assertRaisesRegex(ValueError, "invalid activity"):
                activity(a["activity"] | {k: value})
        del a["activity"]["indirect"]
        with self.assertRaisesRegex(ValueError, "invalid activity"):
            all_features(a)

    def test_timeout_is_strict_and_reference_instability_is_visible(self):
        import numpy as np
        rows = [sample("a", 1, 100), sample("b", 2, 100), sample("c", 3, 100)]
        rows[0]["gce_samples_ns"][0] = 90_000_000
        result = metric(rows, np.array([90, 110, 111]), lambda _: True)
        self.assertEqual(result["false_pass_at_90pct"], 1)
        self.assertEqual(result["false_pass_vs_all"], 0)
        self.assertEqual(result["false_timeout_at_110pct"], 1)
        self.assertEqual(result["false_timeout_vs_all"], 1)
        self.assertEqual(result["all_above_90pct"], 2)
        self.assertEqual(result["all_at_most_110pct"], 3)
        self.assertEqual(result["both_limits_stable"], 2)
        self.assertEqual(result["errors_when_both_stable"], 1)

    def test_no_incomplete_speed_pairs(self):
        a, b = sample("a", 40, 20), sample("b", 60, 30)
        self.assertIsNone(paired_cost([a, b]))
        for row, first in ((a, "v14"), (b, "v15")):
            row["first"], row["language"] = first, "CPP20"
            row["v14"] = {k: row[k] for k in (*BASE, "cpu_ns", "wall_ns")}
        a["v14"].update(instructions=30, cpu_ns=3)
        result = paired_cost([a, b])
        self.assertEqual(result["costs"]["all"]["ratio"], .5)
        self.assertEqual(result["work_changes"], {"a": {"instructions": 10}})
        del b["v14"]
        with self.assertRaisesRegex(ValueError, "baseline"):
            paired_cost([a, b])

    def test_submillisecond_fraction_exactly_at_limit(self):
        import numpy as np
        row = sample("equality", 40, 1)
        row["gce_samples_ns"] = [1_701_000] + [1_890_000] * 5 + [2_079_000]
        result = metric([row], np.array([1.701]), lambda _: True)
        self.assertEqual(result["false_pass_at_90pct"], 1)
        self.assertEqual(result["all_above_90pct"], 0)
        self.assertEqual(result["all_at_most_110pct"], 1)
        self.assertEqual(result["both_limits_stable"], 0)
        self.assertEqual(metric([row], np.array([2.079]), lambda _: True)["false_timeout_at_110pct"], 0)

    def test_registration_and_evidence(self):
        _, rows = load(HERE / "native216.jsonl")
        self.assertEqual(len(rows), 216)
        self.assertEqual(len({r["problem"] for r in rows}), 18)
        train = [r for r in rows if r["panel"] == "expanded"]
        transfer = [r for r in rows if r["panel"] == "transfer"]
        for k in ("source_sha256", "binary_sha256", "input_sha256"):
            self.assertTrue({r[k] for r in train}.isdisjoint(r[k] for r in transfer))
        changed = copy.deepcopy(rows)
        for r in changed:
            r["cpu_ns"] = r["wall_ns"] = 1
        self.assertEqual(conflicts(rows), conflicts(changed))

    def test_fresh_panel_is_independent(self):
        meta, rows = load(HERE / "native216.jsonl")
        other, fresh = load(HERE / "fresh128.jsonl", "fresh")
        self.assertEqual(len(fresh), 128)
        self.assertEqual(len({r["problem"] for r in fresh}), 8)
        for k in ("client", "drrun", "core", "v14"):
            self.assertEqual(meta[k], other[k])
        for k in ("problem", "source_sha256", "binary_sha256", "input_sha256", "request_sha256"):
            self.assertTrue({r[k] for r in rows}.isdisjoint(r[k] for r in fresh))
        frozen = score(rows)["results"]
        self.assertEqual(external_scores(frozen, fresh)["results"]["work"]["largest_tier"]["n"], 32)
        atlas_meta, atlas = load(HERE / "atlas512.jsonl", "atlas")
        self.assertEqual(len(atlas), 512)
        self.assertEqual(len({r["problem"] for r in atlas}), 32)
        for k in ("client", "drrun", "core", "v14"):
            self.assertEqual(meta[k], atlas_meta[k])
        for k in ("problem", "source_sha256", "binary_sha256", "input_sha256", "request_sha256"):
            self.assertTrue({r[k] for r in rows + fresh}.isdisjoint(r[k] for r in atlas))
            self.assertTrue({r[k] for r in atlas if r["split"] == "development"}.isdisjoint(
                r[k] for r in atlas if r["split"] == "reserved"))
        self.assertEqual(external_scores(frozen, atlas)["results"]["work"]["reserved"]["n"], 176)


if __name__ == "__main__":
    unittest.main()
