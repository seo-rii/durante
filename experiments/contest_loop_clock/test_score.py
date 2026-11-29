import unittest
from collections import defaultdict
from copy import deepcopy

from experiments.contest_loop_clock.score import history, models, score


class LoopForecasts(unittest.TestCase):
    def setUp(self):
        self.cases, self.rows = [], []
        for (name, solver), (_, _, digest) in history()[1].items():
            self.cases.append(dict(case=name, solver=solver, split="history", input_sha256=digest,
                                   amount_iterations=200 if solver == "bundles" else None))
            self.rows.append(dict(graph=name, solver=solver, rep=0, mode="histogram", sites={"11": 5, "2": 5}))
        for i in range(6):
            for solver in ("bundles", "residue", "frontier"):
                name = "fresh" + str(i)
                self.cases.append(dict(case=name, solver=solver, split="fresh", amount_iterations=4))
                for mode, reps in (("native", 5), ("both", 2), ("histogram", 2)):
                    for rep in range(reps):
                        self.rows.append(dict(graph=name, solver=solver, rep=rep, mode=mode, cpu_ns=1000 + rep,
                                              features=dict(cycles=42, bytes=35), sites={"11": 300}))

    def test_historical_selection_and_output_coverage(self):
        result = score(self.rows, self.cases)
        self.assertEqual(result["historical_models"]["bundles"]["hottest"], "2")
        self.assertEqual(result["historical_models"]["frontier"]["training_cases"], 4)
        self.assertTrue(all(c["hottest_site_visits"] == 0 for c in result["cells"]))
        self.assertEqual(result["overall"]["binary_work_hot"]["cases"], 18)
        self.assertEqual(result["overall"]["source_iterations"]["cases"], 6)
        altered = deepcopy(self.rows)
        for row in altered:
            if row["mode"] == "native":
                row["cpu_ns"] *= 3
        other = score(altered[::-1], self.cases)
        for a, b in zip(result["cells"], other["cells"]):
            self.assertEqual(a["forecast_ns"], b["forecast_ns"])
            self.assertNotEqual(a["signed_relative_error"], b["signed_relative_error"])

    def test_excluded_binary_cannot_change_other_binary_prices(self):
        def make_groups(rows):
            by_case = defaultdict(list)
            for row in rows:
                by_case[row["graph"], row["solver"]].append(row)
            return by_case

        previous = models(self.cases, make_groups(self.rows))[1]
        altered = deepcopy(self.rows)
        for row in altered:
            if row["solver"] == "frontier" and row["mode"] == "histogram":
                row["sites"] = {"999": 93}
        updated = models(self.cases, make_groups(altered))[1]
        self.assertEqual(updated["frontier"]["hottest"], "999")
        self.assertEqual(updated["frontier"]["prices"]["other_work_visits"],
                         previous["frontier"]["prices"]["other_work_visits"])
        with self.assertRaises(AssertionError):
            score(self.rows[:-1], self.cases)
