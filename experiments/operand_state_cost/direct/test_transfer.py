import unittest

from workload import KNOWN, TRANSFER, schedule, score


class DirectTransfer(unittest.TestCase):
    def test_counterbalance_and_groups(self):
        data = []
        schedule_ = schedule()
        self.assertEqual(len(set(schedule_)), 144)
        for graph, solver in (*KNOWN, *TRANSFER):
            arms = [arm for g, s, _, mode, arm in schedule_ if (g, s, mode) == (graph, solver, "both")]
            self.assertEqual(sorted(arms[::2]), ["candidate", "candidate", "reference", "reference"])
        for graph, solver, rep, mode, arm in schedule_:
            times = {"reference": 100, "candidate": 90 if (graph, solver) in KNOWN else 120, "native": 10}
            cpu = times[arm]
            data.append(dict(graph=graph, solver=solver, rep=rep, mode=mode, arm=arm, cpu_ns=cpu,
                             start_ns=0, end_ns=cpu, terminal={}, features={}))
        result = score(data)["groups"]
        self.assertEqual(result["known"]["median_faster_cells"], 6)
        self.assertEqual(result["transfer"]["median_faster_cells"], 0)
        self.assertEqual(result["all"]["aggregate_cpu_ratio"], 1.05)
        next(r for r in data if r["arm"] == "candidate")["terminal"] = {"instructions":1}
        with self.assertRaises(AssertionError):
            score(data)


if __name__ == "__main__":
    unittest.main()
