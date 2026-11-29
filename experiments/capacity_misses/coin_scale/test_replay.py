from fractions import Fraction
from itertools import product
import unittest

import replay


class CoinCalibrationTests(unittest.TestCase):
    def test_interpolation_extrapolation_and_signed_intercept(self):
        self.assertEqual(replay.affine(10, 2, 20, 7, 15), Fraction(9, 2))
        self.assertEqual(replay.affine(10, 2, 20, 7, 30), 12)
        with self.assertRaises(ValueError):
            replay.affine(10, 2, 10, 7, 15)

    def test_inclusive_limit_and_native_spread(self):
        self.assertEqual(replay.classify([1, 2], 2, 2), "correct")
        self.assertEqual(replay.classify([2, 3], 2, 2), "native_mixed")
        self.assertEqual(replay.classify([3, 4], 2, 2), "false_accept")
        self.assertEqual(replay.classify([1, 2], 3, 2), "false_timeout")

    def test_heldout_predictions_use_only_training_anchors_and_target_count(self):
        proto = dict(solvers=["x"], training=["low", "high"], holdout=["mid", "far"],
                     targets=dict(low=10, high=20, mid=15, far=30), deadlines_ms=[1])
        train = {"x-low": dict(instructions=10, native_us=[20]*7),
                 "x-high": dict(instructions=20, native_us=[30]*7)}
        valid = {"x-mid": dict(instructions=15, native_us=[25]*7),
                 "x-far": dict(instructions=30, native_us=[40]*7)}
        correct = replay.calibration(train, valid, proto)
        self.assertTrue(correct["meets_criterion"])
        valid["x-far"]["native_us"] = [400]*7
        different_observation = replay.calibration(train, valid, proto)
        self.assertFalse(different_observation["meets_criterion"])
        self.assertEqual(different_observation["models"]["two_anchors"]["cases"]["x-far"]["predicted_us"], "40")

    def test_greedy_oracle_with_exhaustive_representations(self):
        for target in range(20):
            coins = [1, 3, 9]
            best = min(sum(c) for c in product(*(range(target // v + 1) for v in coins))
                       if sum(a*b for a, b in zip(c, coins)) == target)
            self.assertEqual(replay.inputs["oracle"](target, coins), f"{best}\n".encode())
