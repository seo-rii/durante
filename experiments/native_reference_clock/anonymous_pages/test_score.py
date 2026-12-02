from fractions import Fraction
import unittest

import score


def run(cpu, system, faults=100, total=128, anonymous=40):
    return dict(cpu_ns=cpu, system_ns=system, minor_faults=faults,
                peak_rss_kib=total, sampled_anon_rss_peak_kib=anonymous)


class CommonClockTest(unittest.TestCase):
    def test_full_receipt_replay_matches_the_published_result(self):
        report = score.replay()
        self.assertEqual(report, score.read(score.HERE / "results.json"))
        self.assertFalse(report["qualified"])
        self.assertEqual(sum(j["rows"] for j in report["journals"].values()), 888)
        self.assertEqual(report["summary"]["all"]["anonymous_rss"]["within_30pct"], 23)
        self.assertEqual(report["summary"]["transfer"]["anonymous_rss"]["within_30pct"], 8)
        jvm = report["cases"]["jvm-subset-sum-extended"]
        self.assertTrue(jvm["floor_exceeds_upper_limit"])
        self.assertGreater(Fraction(*jvm["scaled_user_floor_ns"]), Fraction(13, 10) * jvm["reference_ns"])
        self.assertEqual(report["fastest_repeat_sensitivity"]["summary"]["all"]["anonymous_rss"]["within_30pct"], 23)

    def test_scale_is_one_median_of_control_ratios(self):
        refs = {"jvm": 12, "beam": 32, "js": 9, "pypy": 5}
        rows = {k: [run(t, 0) for t in vals] for k, vals in
                {"jvm": (1000, 6, 4), "beam": (8, 8, 8), "js": (3, 3, 3), "pypy": (5, 5, 5)}.items()}
        self.assertEqual(score.worker_scale(refs, rows), Fraction(5, 2))

    def test_price_limited_by_both_faults_and_scaled_system_cpu(self):
        self.assertEqual(score.prices(run(40, 10), Fraction(2), Fraction(1), 4),
                         {"scaled_cpu": 80, "total_rss": 60, "anonymous_rss": 70})
        self.assertEqual(score.prices(run(40, 10, faults=1), Fraction(2), Fraction(1), 4)["anonymous_rss"], 79)
        self.assertEqual(score.prices(run(40, 0), Fraction(2), Fraction(1), 4)["anonymous_rss"], 80)
        self.assertIsNone(score.prices(run(40, 10, anonymous=None), Fraction(2), Fraction(1), 4)["anonymous_rss"])
        self.assertEqual(score.prices(run(40, 10, anonymous=0), Fraction(2), Fraction(1), 4)["anonymous_rss"], 80)

    def test_rank_follows_worker_median_and_includes_all_five(self):
        samples = [[1, 1, 500], [22, 25, 26], [9, 90, 91], [20, 200, 500], [11, 87, 300]]
        median_by_worker = [score.aggregate(group) for group in samples]
        self.assertEqual(score.second_of_five(median_by_worker), 25)
        samples[4][0] = None
        self.assertIsNone(score.second_of_five([score.aggregate(group) for group in samples]))
        with self.assertRaisesRegex(ValueError, "five"):
            score.second_of_five(median_by_worker[:4])

    def test_threshold_is_inclusive_before_integer_or_percent_rounding(self):
        for ok in (70, 130):
            self.assertTrue(score.clock_result(ok, 100)["within_30pct"])
        for fail in (Fraction(699999, 10000), Fraction(1300001, 10000), None):
            self.assertFalse(score.clock_result(fail, 100)["within_30pct"])
        self.assertIsNone(score.clock_result(100, None)["error_pct"])

    def test_missing_host_and_missing_target_sample_never_release_the_clock(self):
        reg = dict(targets=[{"case": "a"}, {"case": "b"}], reference_controls={"control": 100},
                   previous_targets=["a"], unseen_targets=["b"], page_price_ns=[1, 1], page_kib=4)
        hosts = {h: {"control": [run(100, 10)] * 3, "a": [run(100, 10)] * 3,
                     "b": [run(100, 10, anonymous=0)] * 3} for h in score.SLOTS}
        hosts["gce"] = {"a": [run(100, 20)] * 7, "b": [run(100, 20)] * 7}
        self.assertTrue(score.compare(reg, hosts)["qualified"])
        hosts["h2"]["a"][0] = run(100, 10, anonymous=None)
        result = score.compare(reg, hosts)
        self.assertFalse(result["qualified"])
        self.assertEqual(result["summary"]["all"]["anonymous_rss"]["available"], 1)
        self.assertEqual(result["summary"]["all"]["scaled_cpu"]["available"], 2)
        hosts["h2"]["a"][0] = run(100, 10, anonymous=0)
        hosts["gce"]["b"][0] = run(100, 20, anonymous=None)
        result = score.compare(reg, hosts)
        self.assertFalse(result["qualified"])
        self.assertFalse(result["cases"]["b"]["models"]["anonymous_rss"]["within_30pct"])
        self.assertEqual(result["summary"]["all"]["anonymous_rss"]["available"], 2)
        self.assertEqual(result["summary"]["all"]["anonymous_rss"]["complete"], 1)
        hosts["h2"] = {}
        self.assertEqual(score.compare(reg, hosts)["summary"]["all"]["scaled_cpu"]["available"], 0)


if __name__ == "__main__":
    unittest.main()
