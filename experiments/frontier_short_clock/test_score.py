import copy
import unittest
from unittest.mock import patch

from experiments.contest_shape_clock.ladder import fit_affine_features
from experiments.frontier_short_clock.score import SITE, fit_models, historical_panel, score


class ShortForecasts(unittest.TestCase):
    def test_frozen_four_input_fit_and_site(self):
        old, base, published = historical_panel()
        self.assertEqual(len(old), 4)
        self.assertEqual({r["case"]: r["hottest_site_visits"] for r in old}, {
            "coins-stepped": 2021742, "coins-upper-band": 1884546, "coins-mixed": 6874740, "coins-modular": 1738242,
        })
        prices = fit_models(old, base, published, [])
        self.assertEqual(prices["historical_hot"]["ns_per_visit"], 1.51837187744285)
        self.assertEqual(prices["shared_offset_hot_allocation"]["offset_ns"], base)

    def test_fixed_offset_keeps_original_relative_weights(self):
        # The sample below the fixed offset contributes a negative residual.
        # At the constrained optimum its influence remains in the other slope.
        rows = [(5, 1, 0), (15, 1, 0), (20, 0, 2)]
        self.assertEqual(fit_affine_features(rows, fixed_offset=10), [10, 0, 5])
        self.assertEqual(fit_affine_features([(10, 1), (40, 2)], fixed_offset=6),
                         [6, (4/100 + 68/1600) / (1/100 + 4/1600)])
        with self.assertRaises(ValueError):
            fit_affine_features(rows, fixed_offset=-1)

    def test_holdouts_do_not_select_prices_and_absent_site_counts_zero(self):
        old = [dict(case=f"old-{i}", input_sha256=f"old-{i}", median_native_ns=10 + i,
                    hottest_site_visits=i, allocation_bytes=i + 1) for i in range(4)]
        cases, data = [], []
        groups = [("calibration", "anchor", i + 1) for i in range(4)]
        groups += [("holdout", family, scale) for family in ("direct", "sparse", "mixed", "dense") for scale in (1, 8, 32)]
        for i, (split, family, scale) in enumerate(groups):
            name = f"new-{i}"
            row = dict(case=name, family=family, scale=scale, target=10 * scale, input_sha256=name,
                       split=split, stdout_sha256="oracle")
            cases.append(row)
            for mode, n in [("native", 9), ("histogram", 2)]:
                for rep in range(n):
                    data.append(dict(graph=name, solver="frontier", mode=mode, rep=rep, stdout_sha256="oracle",
                                     sites={} if family == "direct" else {SITE: i}, cpu_ns=20 + i + rep))
        with patch("experiments.frontier_short_clock.score.historical_panel", return_value=(old, 8, [10, 1])):
            result = score(data, cases)
            changed = copy.deepcopy(data)
            for r in changed:
                if r["graph"] == "new-5" and r["mode"] == "native":
                    r["cpu_ns"] += 500
            rescored = score(changed, cases)
        self.assertEqual(result["prices"], rescored["prices"])
        self.assertEqual(result["cells"][1]["forecast_ns"], rescored["cells"][1]["forecast_ns"])
        self.assertNotEqual(result["cells"][1]["signed_relative_error"], rescored["cells"][1]["signed_relative_error"])
        self.assertEqual([r["hottest_site_visits"] for r in result["cells"][:3]], [0, 0, 0])
        self.assertEqual(result["overall"]["calibrated_hot_allocation"]["cases"], 12)
        self.assertEqual(result["scale_1_to_32"]["direct"]["forecast_change_ns"]["historical_hot"], 0)


if __name__ == "__main__":
    unittest.main()
