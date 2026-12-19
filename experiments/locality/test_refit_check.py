"""Keep labels, predictions and the frozen worker authority separate."""
from unittest import TestCase, mock

from . import refit_check as check


class Refit(TestCase):
    def test_clock_only_bounds_include_launch_once_and_round_up_once(self):
        ticks = check.model.TICKS
        frozen = dict(prices=dict(launch=ticks // 2, instructions=ticks, movs_bytes=ticks // 2,
                                  stos_bytes=ticks // 4, changes=ticks), rep_prices=dict(movs_wide_bytes=1))
        work = dict(launch=1, instructions=3, movs_bytes=2, stos_bytes=2, movs_wide_bytes=2, changes=4)
        prices = check.clock_prices(frozen)
        self.assertEqual(check.model.estimate_ns(work, prices["untyped"]), 3)
        self.assertEqual(check.model.estimate_ns(work, prices["typed"]), 5)
        self.assertEqual(check.model.estimate_ns(work, frozen), 10)
        # A single extra paid byte breaks the exact tie in the typed projection.
        work["stos_bytes"] += 1
        self.assertEqual(check.model.estimate_ns(work, prices["typed"]), 6)
        for key in ("prices", "rep_prices"):
            with self.assertRaisesRegex(ValueError, "nonnegative"):
                check.clock_prices(dict(frozen, **{key: dict(frozen[key], extra=-1)}))

    def test_inclusive_threshold_and_half_ns_medians(self):
        rows = [dict(problem=p, gce_samples_ns=samples) for p, samples in
                (("a", [100]), ("b", [100, 101]), ("c", [100, 100]))]
        result = check.paired(rows, [131, 70, 130], [130, 71, 69])
        self.assertEqual((result["gained_30pct"], result["lost_30pct"]), (2, 1))
        self.assertEqual(result["problems"], dict(n=3, median_better=2, median_worse=1))
        with self.assertRaises(ValueError):
            check.paired(rows, [131, 70], [130, 71, 69])

    def test_price_selection_has_neither_test_counters_nor_labels(self):
        original, current, *_ = check.revision.validate(check.revision.read())
        current = [dict(row, current=True) for row in current]
        model = check.model
        frozen = model.read_model()
        walks = model.calibration_walks(frozen["engine"])
        calls = []

        def fit(train, *, anchors):
            self.assertIs(anchors, walks)
            self.assertEqual(len({bool(row.get("current")) for row in train}), 1)
            calls.append([r["case"] for r in train])
            return dict(frozen, ridge=.3)

        with mock.patch.object(model, "fit", side_effect=fit):
            result = check.excluded(original, current, walks, by_problem=True)
        expected = [[row["case"] for row in original if row["problem"] != p]
                    for p in sorted({row["problem"] for row in original})]
        self.assertEqual(calls[::2], expected)
        self.assertEqual(calls[1::2], expected)
        self.assertEqual(result["problems"], dict(n=74, median_better=0, median_worse=0))
        self.assertEqual(result["original"]["n"], 984)
        with self.assertRaisesRegex(ValueError, "registrations"):
            check.excluded(original, current[::-1], walks)

    def test_original_prices_reproduce_worker_decisions_before_hypothetical_refit(self):
        frozen = check.model.read_model()
        report = check.score()
        self.assertEqual(check.model.read_model(), frozen)
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["penalties"], dict(original=.3, refit=.03))
        self.assertEqual(report["development"]["original"]["within_20pct"], 819)
        self.assertEqual(report["development"]["refit"]["within_20pct"], 868)
        excluded = report["excluded_panel"]
        self.assertEqual((excluded["gained_30pct"], excluded["lost_30pct"]), (4, 28))
        self.assertEqual(excluded["problems"], dict(n=74, median_better=29, median_worse=45))
        self.assertEqual({k: (d["original"]["n"], d["original"]["within_30pct"], d["refit"]["within_30pct"])
                          for k, d in report["external"].items()},
                         dict(aonohako_wait_rusage=(87, 83, 80), standalone_wait4=(18, 18, 17),
                              parallel=(64, 61, 63), seeded_worker=(160, 160, 160),
                              first_52=(52, 47, 47), latest_187=(187, 175, 176)))
        for name, missed, false in (("original", 0, 0), ("refit", 2, 3)):
            self.assertEqual(report["worker_limits"][name],
                             [dict(n=624, split=12, native_timeouts=249, false_pass=missed, false_timeout=false)] * 3)
        for name, possible in (("typed", 32), ("untyped", 4)):
            self.assertEqual(report["clock_only"][name], [
                dict(n=624, split=12, native_timeouts=249, false_pass=249 - possible, false_timeout=0)] * 3)
