"""Check historical label selection without replaying any past client."""
from collections import Counter
from statistics import median
from unittest import TestCase, mock

from experiments.locality import atlas_repeats as study, atlas_replay, revision


def sample(ns, panel="legacy"):
    return dict(panel=panel, problem="problem", language="CPP20", binary_sha256="binary",
                input_sha256="stdin", expected_sha256="answer", source_sha256="source",
                request_sha256="request", gce_samples_ns=[ns] * 7)


class AtlasRepeats(TestCase):
    def test_registered_intersection_uses_only_separate_acquisitions(self):
        rows = revision.read(atlas_replay.ARCHIVE)["reference"]
        pairs = study.matches(rows)
        self.assertEqual(len(pairs), 494)
        self.assertEqual(len({r["request_sha256"] for _, r in pairs}), len(pairs))
        self.assertTrue(all(new["panel"] == "legacy" for _, new in pairs))
        self.assertEqual(Counter(old["panel"] for old, _ in pairs), {
            "transfer": 96, "expanded": 80, "parallel": 64, "counter": 16, "observer": 32, "paired": 16,
            "component-corpus100-startup": 40, "confirmation100-blind": 40,
            "scalar-grid": 8, "scalar-coins": 8, "native-transfer": 8, "simd": 4, "threaded": 4,
            "runtime-matrix": 30, "native-sensitivity": 48})
        # A native-only comparison. No metered work is read for the estimate.
        result = study.compare(pairs, [median(old["gce_samples_ns"]) for old, _ in pairs])
        self.assertEqual(result["within_20pct"], dict(possible=491, incompatible=3, both=486))
        self.assertEqual(result["within_30pct"], dict(possible=491, incompatible=3, both=489))
        self.assertEqual(result["separable_limits"], dict(n=9, earlier_faster=9, atlas_faster=0))

    def test_wrong_request_boundary_or_incomplete_repeats(self):
        old, current = sample(10, "paired"), sample(20)
        self.assertTrue(study._check_pair(old, current))
        self.assertFalse(study._check_pair(sample(20, "atlas"), sample(20, "new")))
        for change in (dict(request_sha256="other"), dict(expected_sha256="other"), dict(source_sha256="different"),
                       dict(reference="standalone_wait4"), dict(gce_samples_ns=[20] * 7),
                       dict(gce_samples_ns=[10] * 6), dict(gce_samples_ns=[10] * 14),
                       dict(gce_samples_ns=[10] * 6 + [True])):
            with self.assertRaises(ValueError):
                study._check_pair(dict(old, **change), current)

    def test_integer_intersection_and_opposite_unanimous_limits(self):
        # Equal endpoint at 120 ns. The 2 ns / 3 ns pair would intersect
        # only at 2.4 ns, which the integer estimator cannot return.
        pairs = [(sample(100), sample(150)), (sample(3), sample(2))]
        result = study.compare(pairs, [120, 2])
        self.assertEqual(result["within_20pct"], dict(possible=1, incompatible=1, both=1))
        fast, slow = sample(1_000_000), sample(1_000_001)
        for left, right, who in ((fast, slow, "earlier_faster"), (slow, fast, "atlas_faster")):
            self.assertEqual(study.compare([(left, right)], [1_000_000])["separable_limits"][who], 1)
        slow["gce_samples_ns"][0] = 1_000_000
        self.assertEqual(study.compare([(fast, slow)], [1_000_000])["separable_limits"]["n"], 0)

    def test_one_frozen_prediction_per_input_across_both_labels(self):
        pairs = [(sample(100, "expanded"), sample(150)), (sample(100, "paired"), sample(120))]
        frozen = study.model.read_model()
        current = [r for _, r in pairs]
        with (mock.patch.object(study, "matches", return_value=pairs),
              mock.patch.object(study.validation, "times", return_value={"ordinary": [120, 130]}) as times):
            result = study.score(current, frozen)
            times.assert_called_once_with(current, {"ordinary": frozen})
            self.assertEqual(result["all"]["within_20pct"]["both"], 1)
            self.assertEqual(result["training"]["within_20pct"]["both"], 1)
            self.assertEqual(result["other"]["within_20pct"]["both"], 0)
            with self.assertRaises(ValueError):
                study.score(current, dict(frozen, prices={}))
