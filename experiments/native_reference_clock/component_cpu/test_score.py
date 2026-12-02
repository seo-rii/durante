from fractions import Fraction
import unittest

import score


def metrics(user, system, minor=40, rss=60):
    return dict(user_ns=user, system_ns=system, cpu_ns=user + system, minor_faults=minor, peak_rss_kib=rss)


class ComponentClockTest(unittest.TestCase):
    def test_replays_registered_jobs_and_all_published_estimates(self):
        out = score.replay()
        self.assertEqual(out, score.read(score.HERE / "results.json"))
        self.assertTrue(out["qualified"])
        self.assertEqual(sum(j["rows"] for j in out["journals"].values()), 1064)
        self.assertEqual(out["summary"]["transfer"]["component_total_rss"]["within_30pct"], 8)
        self.assertEqual(out["summary"]["all"]["component_total_rss"]["within_30pct"], 32)

    def test_calibrates_each_measured_component_against_its_own_reference(self):
        groups = {"a": [metrics(2, 12), metrics(4, 8), metrics(8, 2)],
                  "b": [metrics(15, 4)] * 3}
        reference = {"a": dict(cpu_ns=11, user_ns=6, system_ns=4),
                     "b": dict(cpu_ns=25, user_ns=30, system_ns=8)}
        result = score.scales(reference, groups)
        self.assertEqual(result["user_ns"], Fraction(7, 4))
        self.assertEqual(result["system_ns"], Fraction(5, 4))
        self.assertEqual(result["cpu_ns"], (Fraction(11, 12) + Fraction(25, 19)) / 2)
        groups["b"] = [metrics(15, 0)] * 3
        result = score.scales(reference, groups)
        self.assertIsNone(result["system_ns"])
        self.assertIsNotNone(result["cpu_ns"])
        self.assertIsNone(score.estimates(metrics(2, 5), result, Fraction(1), 4)["component_total_rss"])

    def test_two_independent_scales_with_system_credit_and_resident_cap(self):
        s = dict(user_ns=Fraction(2), system_ns=Fraction(3), cpu_ns=Fraction(4))
        for row, expected in ((metrics(7, 9, 100, 40), 31), (metrics(7, 9, 2, 200), 39),
                              (metrics(7, 9, 100, 400), 14), (metrics(7, 9, 0, 40), 41)):
            self.assertEqual(score.estimates(row, s, Fraction(1), 4)["component_total_rss"], expected)
        raw = score.estimates(metrics(7, 9, 100, 40), s, Fraction(1), 4)
        self.assertEqual(raw["scaled_cpu"], 64)
        self.assertEqual(raw["shared_total_rss"], 54)

    def test_missing_worker_or_zero_component_is_never_replaced(self):
        reg = dict(targets=[{"case": "case"}], previous_targets=[], unseen_targets=["case"],
                   reference_components={"ctl": dict(cpu_ns=10, user_ns=8, system_ns=2)},
                   page_price_ns=[1, 1], page_kib=4)
        groups = {h: {"ctl": [metrics(8, 2)] * 3, "case": [metrics(8, 2, 0)] * 3} for h in score.SLOTS}
        groups["gce"] = {"case": [metrics(8, 2)] * 7}
        self.assertTrue(score.compare(reg, groups)["qualified"])
        groups["h1"]["ctl"] = [metrics(10, 0)] * 3
        result = score.compare(reg, groups)
        self.assertFalse(result["qualified"])
        self.assertEqual(result["summary"]["transfer"]["component_total_rss"]["available"], 0)
        self.assertEqual(result["summary"]["transfer"]["shared_total_rss"]["available"], 1)
        groups["h1"] = {}
        self.assertIsNone(score.compare(reg, groups)["cases"]["case"]["models"]["scaled_cpu"]["estimate_ns"])


if __name__ == "__main__":
    unittest.main()
