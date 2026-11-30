from copy import deepcopy
import unittest

from experiments.coin_solver_clock.score import comparisons, summarize


class CrossSolverScoring(unittest.TestCase):
    def setUp(self):
        self.cells = []
        for solver, native, price in (("bundles", [1, 2, 3], 2), ("frontier", [2, 5, 6], 5),
                                     ("residue", [10, 11, 12], 10)):
            self.cells.append(dict(case="shared", solver=solver, input_sha256="same", native_ns=[n*10**6 for n in native],
                                   median_native_ns=native[1]*10**6, forecast_ns=dict(selected=price*10**6,
                                   hot_only=None, residue_transfer=price*10**6 if solver=="residue" else None)))

    def test_range_ties_and_mixed_native_deadline(self):
        out = comparisons(self.cells)
        self.assertEqual((out["pair_count"], out["separated_pairs"], out["separated_correct"]), (3, 2, 2))
        self.assertEqual(out["deadlines"][0]["budget_ms"], 6)
        self.assertEqual((out["unanimous_sides"], out["unanimous_correct"]), (3, 3))
        self.cells[1]["native_ns"][2] += 1
        out = comparisons(self.cells)
        self.assertEqual(out["mixed_sides"], 1)
        self.assertIsNone(out["deadlines"][0]["solvers"]["frontier"]["agrees"])

    def test_abstention_and_unmatched_input(self):
        self.cells[0]["forecast_ns"]["selected"] = None
        out = comparisons(self.cells)
        self.assertIsNone(out["deadlines"][0]["budget_ms"])
        self.assertEqual(out["separated_unpriced"], 1)
        stats = summarize(self.cells)
        self.assertEqual((stats["selected"]["cases"], stats["selected"]["priced"]), (3, 2))
        self.assertEqual(stats["residue_transfer"]["cases"], 1)
        self.assertIsNone(stats["hot_only"]["worst_absolute_relative_error"])
        other = deepcopy(self.cells)
        other[-1]["input_sha256"] = "different"
        with self.assertRaises(ValueError):
            comparisons(other)
