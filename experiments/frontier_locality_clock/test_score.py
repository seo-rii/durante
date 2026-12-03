import unittest

from experiments.frontier_locality_clock.score import FEATURES, MODELS, calibration, features_from_profiles, fit, forecast


class LocalityPrice(unittest.TestCase):
    def test_relative_fit_and_nonnegative_boundary(self):
        rows = [dict(native_ns=17, startup_ns=2, queue=5, misses=0),
                dict(native_ns=25, startup_ns=6, queue=5, misses=2)]
        self.assertEqual(fit(rows, FEATURES["visited_misses"]), dict(queue=3, misses=2))
        rows[1]["native_ns"] = 17
        result = fit(rows, FEATURES["visited_misses"])
        self.assertEqual(result["misses"], 0)
        self.assertGreater(result["queue"], 0)
        self.assertLess(result["queue"], 3)

    def test_identical_site_counts_and_validated_bounds(self):
        m = dict(queue_site="1", fill_site="2")
        self.assertEqual(features_from_profiles([{"1": 6}, {"1": 6, "9": 3}], m), (6, 0, 0))
        with self.assertRaises(ValueError):
            features_from_profiles([{"1": 6}, {"1": 7}], m)
        for counts in ((2,1,3,0), (2,1,1,2), (False,1,0,0)):
            with self.assertRaises(ValueError):
                forecast(m, *counts)

    def test_archived_calibration_and_unsupported_fill(self):
        model = calibration()
        self.assertEqual(len(model["history_inputs"]), 28)
        self.assertAlmostEqual(model["prices"]["visited_misses"]["misses"], 2.28268472686)
        self.assertEqual(set(forecast(model, 6, 18, 4, 2)), set(MODELS))
        self.assertEqual(forecast(model, 6, 17, 4, 2), dict.fromkeys(MODELS))
        fwd, rev = (forecast(model, 20, 18, 16, misses) for misses in (2, 8))
        self.assertEqual([k for k in MODELS if rev[k] != fwd[k]], ["visited_misses"])
