import unittest

from experiments.frontier_fill_clock.score import (
    MODELS, SITE, calibration, forecast, interpolate, select_fill_site, summarize,
)


class FillClock(unittest.TestCase):
    def test_choose_increasing_non_queue_site(self):
        small = [{SITE: 6, "5": 2}, {SITE: 6, "5": 4}]
        large = [{SITE: 200, "12": 4, "9": 4}, {SITE: 210, "12": 6, "9": 6}]
        self.assertEqual(select_fill_site(small, large), "9")
        with self.assertRaises(ValueError):
            select_fill_site(small, small)

    def test_five_historical_controls_and_prices(self):
        m = calibration()
        self.assertEqual(m["fill_site"], "919126")
        self.assertEqual([r["fill_visits"] for r in m["knots"]], [18, 4112, 32784, 131086, 148497])
        for k in m["knots"]:
            times = forecast(m, k["queue_visits"], k["fill_visits"], k["allocation_bytes"])
            self.assertAlmostEqual(times["fill_interpolation"], k["median_native_ns"])
            self.assertAlmostEqual(times["allocation_interpolation"], k["median_native_ns"])

    def test_interpolate_inclusive_support_and_count_all_cells(self):
        knots = [{"visits": 1, "startup_ns": 40}, {"visits": 4, "startup_ns": 100},
                 {"visits": 8, "startup_ns": 120}]
        self.assertEqual([interpolate(knots, "visits", x) for x in [0, 1, 3, 4, 6, 8, 9]],
                         [None, 40, 80, 100, 110, 120, None])
        cells = []
        for error in (None, .03, -.6):
            estimates = {name: error for name in MODELS}
            cells.append(dict(forecast_ns=estimates, signed_relative_error=estimates))
        report = summarize(cells)["fill_interpolation"]
        self.assertEqual((report["cases"], report["priced"], report["within_20_percent"]), (3, 2, 1))
        self.assertIsNone(summarize(cells[:1])["fill_interpolation"]["maximum_absolute_relative_error"])


if __name__ == "__main__":
    unittest.main()
