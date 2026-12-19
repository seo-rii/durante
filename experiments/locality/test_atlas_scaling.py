"""Protect the Atlas size assignment, exclusions and exact ratio arithmetic."""
from collections import Counter
from fractions import Fraction
from unittest import TestCase, mock

from experiments.locality import atlas_repeats, atlas_replay, atlas_scaling as study, revision


class AtlasScaling(TestCase):
    def test_registered_curves_and_overlap(self):
        rows = revision.read(atlas_replay.ARCHIVE)["reference"]
        prior = {(r["binary_sha256"], r["input_sha256"]) for r in atlas_repeats.earlier()}
        labels = ["reused" if (r["binary_sha256"], r["input_sha256"]) in prior else r["panel"] for r in rows]
        curves, extra = study.groups(rows, labels)
        self.assertEqual(len(curves), 256)
        per_problem = Counter(c[0]["problem"] for c in curves)
        self.assertEqual(len(per_problem), 32)
        self.assertEqual(set(per_problem.values()), {8})
        self.assertTrue(all(len(c) == 6 and len({r["shard"] for r in c.values()}) == 1 for c in curves))
        self.assertEqual(len(extra), 27)
        self.assertEqual({r["panel"] for r in extra}, {"legacy"})
        self.assertEqual(len({r["problem"] for r in extra}), 11)
        with self.assertRaises(ValueError):
            study.groups(rows[::-1], labels[::-1])
        with self.assertRaises(ValueError):
            study.groups(rows, labels[:-1])
        labels[labels.index("new")] = "reused"
        with self.assertRaises(ValueError):
            study.groups(rows, labels)

    def test_variant_and_provenance(self):
        self.assertEqual(study.coordinates("test-07"), (0, 7))
        self.assertEqual(study.coordinates("test-08"), (1, 0))
        self.assertEqual(study.coordinates("test-47"), (5, 7))
        for changed in ("test-48", "test-1", "test-X0", "test-０１", "12"):
            with self.assertRaises(ValueError):
                study.coordinates(changed)
        root = mock.MagicMock()
        root.__truediv__.return_value = root
        root.read_bytes.return_value = b"changed"
        with self.assertRaises(ValueError):
            study.verify_manifests(root)

    def test_ratio_direction_thresholds_and_ties(self):
        small, large = [10] * 7, [20] * 7
        self.assertEqual(study.ratio(small, large, 5, 12), (Fraction(1, 5), True))
        self.assertEqual(study.ratio(large, small, 20, 13), (Fraction(3, 10), True))
        self.assertEqual(study.ratio(small, large, 30, 30), (Fraction(1, 2), False))
        self.assertIsNone(study.ratio([*small[:-1], 20], large, 10, 20)[1])
        for invalid in ((small[:-1], large, 10, 20), (small, large, False, 20), (small, large, 10, 0)):
            with self.assertRaises(ValueError):
                study.ratio(*invalid)

    def test_nearest_rank_p95_and_integer_coverage(self):
        values = [Fraction(i, 10) for i in range(20)]
        result = study.errors(values)
        self.assertEqual(result["p95_pct"], 180)
        self.assertEqual(result["within_20pct"], 3)
        self.assertEqual(result["within_30pct"], 4)
        self.assertEqual(study.errors([Fraction(3, 10) + Fraction(1, 2**55)])["within_30pct"], 0)

    def test_training_edges_are_not_fresh_and_each_estimate_is_reused(self):
        curve = {i: dict(problem="A", binary_sha256="elf", gce_samples_ns=[10 * (i + 1)] * 7)
                 for i in range(6)}
        extra = [dict(problem="B", binary_sha256="other", gce_samples_ns=[12] * 7)]
        model = study.model.read_model()
        with (mock.patch.object(study, "groups", return_value=([curve], extra)),
              mock.patch.object(study.model, "features", side_effect=lambda r: r),
              mock.patch.object(study.model, "estimate_ns", side_effect=[20, 40, 60, 80, 10, 10, 12]) as predict):
            score = study.score([], model, [])
            self.assertEqual(predict.call_count, 7)
            self.assertEqual(score["all"]["n"], 5)
            self.assertEqual(score["fresh"]["n"], 3)
            self.assertEqual(score["fresh"]["within_20pct"], 3)
            self.assertEqual(score["fresh_by_problem"]["A"]["correct_order"], 3)
            self.assertEqual(score["fresh_problems_all"], dict(n=1, within_20pct=1, within_30pct=1))
            self.assertEqual(score["curves_disjoint_from_training"], 0)
            self.assertEqual(score["crossing_into_training"]["within_30pct"], 0)
            self.assertEqual(score["both_training"]["correct_order"], 0)
            with self.assertRaises(ValueError):
                study.score([], dict(model, prices={}), [])
