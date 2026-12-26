"""Check the launch order and paired CPU cost changes without running a timer."""
from collections import Counter
from itertools import pairwise, permutations
from unittest import TestCase

from . import trial_launch_cost as cost
from collect import Invalid


ARMS = ("native", "engine", "plain", "live")


def samples():
    # Mean user and system microseconds for each input, in arm order.
    cases = {
        "p/a": ((9, 1), (12, 18), (20, 6), (13, 11)),
        "p/b": ((15, 5), (18, 3), (25, 15), (23, 10)),
        "q/c": ((70, 30), (72, 36), (30, 67), (35, 57)),
    }
    return [dict(case=name, arm=arm, cpu_ns=(user + offset + system) * 1000,
                 user_us=user + offset, system_us=system)
            for name, costs in cases.items() for arm, (user, system) in zip(ARMS, costs, strict=True)
            for offset in (-1, -1, -1, 3)]


class LaunchCost(TestCase):
    def test_live_clock_is_a_small_part_of_total_cost_in_both_orders(self):
        report = cost.score()
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["client"], cost.model.R1_CLIENT)
        self.assertEqual(report["overall"]["cases"], 64)
        self.assertEqual(report["overall"]["runs_per_arm"], 512)
        self.assertEqual(set(report["by_size"]), {f"{p}/{size}" for p, sizes in
                         (("recency", (512, 8192, 131072, 524288)), ("subsetweights", (1023, 8191, 32767, 131071)))
                         for size in sizes})
        self.assertEqual(set(report["by_cpu"]), {1, 3})
        for arm in ARMS:
            total = report["overall"]["arms"][arm]["cpu_ns"]
            for axis in ("by_size", "by_problem", "by_cpu"):
                self.assertEqual(sum(group["arms"][arm]["cpu_ns"] for group in report[axis].values()), total)
        for group in report["by_cpu"].values():
            steps = group["steps"]
            clock = steps["live-plain"]["delta_ns_per_run"]
            self.assertGreater(clock, 0)
            self.assertLess(clock, steps["plain-engine"]["delta_ns_per_run"])
            self.assertLess(clock, steps["engine-native"]["delta_ns_per_run"])

    def test_recordings_require_the_exact_order_installation_and_output(self):
        data = cost.trial_counters.pinned("launch-cost-cpu1.json.gz", cost.PINS[1])
        with self.assertRaises(Invalid):
            cost.checked(data, 3)
        with self.assertRaises(Invalid):
            cost.checked(dict(data, meta=data["meta"] | {"client": "different"}), 1)
        rows = data["rows"]
        for changed in (rows[1:], [rows[1], rows[0], *rows[2:]], [rows[0] | {"stdout_sha256": ""}, *rows[1:]]):
            with self.assertRaises(Invalid):
                cost.checked(dict(data, rows=changed), 1)

    def test_positions_and_directed_transitions_are_balanced_per_input(self):
        self.assertEqual((cost.CPUS, cost.ARMS), ((1, 3), ARMS))
        specs = [dict(name=name) for name in ("p/a", "p/b", "q/c")]
        first, second = [list(cost.schedule(specs, cpu)) for cpu in cost.CPUS]
        self.assertCountEqual([s for s, _ in first], specs)
        for (spec, order), other in zip(first, reversed(second), strict=True):
            self.assertEqual(other, (spec, order[::-1]))
            self.assertEqual(len(order), 16)
            groups = [order[i:i + 4] for i in range(0, 16, 4)]
            for group in (*groups, *zip(*groups)):
                self.assertCountEqual(group, ARMS)
            edges = Counter(edge for group in groups for edge in pairwise(group))
            self.assertEqual(edges, Counter(permutations(ARMS, 2)))
        for cpu in (True, 1.0, 0, 2):
            with self.subTest(cpu=cpu), self.assertRaises(Invalid):
                list(cost.schedule(specs, cpu))

    def test_totals_and_medians_use_each_input_mean(self):
        for repeats in (4, 8):
            result = cost.summarize(samples() * (repeats // 4))
            self.assertEqual((result["cases"], result["runs_per_arm"]), (3, 3 * repeats))
            for arm, user, system, middle in (("native", 94, 36, 20), ("engine", 102, 57, 30),
                                               ("plain", 75, 88, 40), ("live", 71, 78, 33)):
                data = result["arms"][arm]
                self.assertEqual(data["user_ns"], user * 1000 * repeats)
                self.assertEqual(data["system_ns"], system * 1000 * repeats)
                self.assertEqual(data["cpu_ns"], (user + system) * 1000 * repeats)
                self.assertAlmostEqual(data["mean_ns"], (user + system) * 1000 / 3)
                self.assertEqual(data["median_case_ns"], middle * 1000)
            # The plain costs change by -4, +19 and -11 us despite the higher mean.
            for step, user, system, middle in (("engine-native", 8, 21, 8), ("plain-engine", -27, 31, -4),
                                                ("live-plain", -4, -10, -5)):
                data = result["steps"][step]
                self.assertAlmostEqual(data["delta_ns_per_run"], (user + system) * 1000 / 3)
                self.assertAlmostEqual(data["delta_user_ns_per_run"], user * 1000 / 3)
                self.assertAlmostEqual(data["delta_system_ns_per_run"], system * 1000 / 3)
                self.assertEqual(data["median_case_delta_ns"], middle * 1000)

    def test_reject_incomplete_or_inconsistent_launches(self):
        rows = samples()
        unnamed = [dict(row, case=1) for row in rows[:16]]
        for bad in ([], rows[1:], rows[4:], rows[::2], rows + rows[:16], rows * 3, unnamed):
            with self.subTest(count=len(bad)), self.assertRaises(Invalid):
                cost.summarize(bad)
        for change in (dict(arm="other"), dict(user_us=10, system_us=-1), dict(user_us=-1, system_us=10),
                       dict(system_us=True), dict(cpu_ns=9000.0), dict(cpu_ns=9001),
                       dict(cpu_ns=0, user_us=0, system_us=0)):
            with self.subTest(change=change), self.assertRaises(Invalid):
                cost.summarize([rows[0] | change, *rows[1:]])
