import unittest

from paired import ARMS, CELLS, REPS, schedule, summarize


def observations(candidate_cpu=80):
    rows = []
    for graph, solver, rep, mode, arm in schedule():
        cpu = {"native": 10, "reference": 100, "candidate": candidate_cpu}[arm]
        rows.append(dict(graph=graph, solver=solver, rep=rep, mode=mode, arm=arm, cpu_ns=cpu,
                         start_ns=0, end_ns=cpu, terminal={"instructions": 123}, features={"instructions": 123}))
    return rows


class MatchedCosts(unittest.TestCase):
    def test_each_arm_goes_first_twice(self):
        trials = schedule()
        self.assertEqual(len(trials), len(set(trials)))
        self.assertEqual(len(trials), 104)
        for graph, solver in CELLS:
            arms = [a for g, s, rep, mode, a in trials if (g, s, mode) == (graph, solver, "both")]
            self.assertEqual({a: arms[::2].count(a) for a in ARMS}, dict.fromkeys(ARMS, REPS // 2))

    def test_gate_checks_each_cell_and_aggregate(self):
        rows = observations(90)
        self.assertTrue(summarize(rows)["passes_cpu_gate"])
        self.assertFalse(summarize(observations(91))["passes_cpu_gate"])
        rows = observations()
        for r in rows:
            if (r["graph"], r["solver"], r["arm"]) == (*CELLS[-1], "candidate"):
                r["cpu_ns"] = 106
        self.assertFalse(summarize(rows)["passes_cpu_gate"])

    def test_counter_mismatch_invalidates_cost_comparison(self):
        rows = observations()
        next(r for r in rows if r["arm"] == "candidate")["terminal"]["instructions"] += 1
        with self.assertRaises(AssertionError):
            summarize(rows)


if __name__ == "__main__":
    unittest.main()
