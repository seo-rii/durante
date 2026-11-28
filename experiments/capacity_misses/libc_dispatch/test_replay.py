import unittest
from fractions import Fraction
from collect import schedule
from replay import measurements


class DispatchTimings(unittest.TestCase):
    def setUp(self):
        self.plan = dict(groups={"problem": {"input": ["reference", "alternative"]}}, rounds=2, seed=46)
        self.rows = []
        for rep, case, order, arm in schedule(self.plan):
            alternative = case[-1] == "alternative"
            cpu = (50 if arm == "host" else 54) if alternative else (25 if arm == "host" else 30)
            self.rows.append(dict(study=case[0], group=case[1], solver=case[2], order=order, arm=arm, round=rep,
                                  cpu_us=cpu, utime_us=cpu - 1, stime_us=1, minflt=1, majflt=0,
                                  maxrss_kb=4, nvcsw=0, nivcsw=0))

    def test_both_counterbalanced_orders_are_used(self):
        orders = {tuple(arms) for _, _, arms, _ in schedule(self.plan)}
        self.assertEqual(orders, {("host", "matched", "matched", "host"),
                                  ("matched", "host", "host", "matched")})

    def test_both_reference_costs_change(self):
        data = measurements(self.plan, self.rows)["problem/input/alternative"]
        self.assertEqual(Fraction(data["relative_ratio_shift"]), Fraction(-1, 10))

    def test_wrong_order_short_or_inconsistent_cpu_field_is_rejected(self):
        for rows in (self.rows[:-1], [self.rows[1], self.rows[0], *self.rows[2:]],
                     [{**self.rows[0], "cpu_us": 10}, *self.rows[1:]]):
            with self.assertRaises(ValueError):
                measurements(self.plan, rows)
