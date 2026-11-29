import unittest

from model import fit
from stats import BOOTS, LIMIT, score
from study import GRAPHS, MODES, NEW, SOLVERS, TRAIN


def synthetic():
    rows, known = [], {boot: [] for boot in BOOTS}
    for graph in GRAPHS:
        for solver in (*SOLVERS, NEW):
            for rep in range(3):
                for factor, mode in enumerate(MODES, start=2):
                    work = {"instructions": LIMIT, "movs": 0, "stos": 4}
                    if mode != "ordinary":
                        work["cycles"] = LIMIT / 4
                    if mode == "both":
                        work["bytes"] = LIMIT * 2
                    if mode == "ordinary" and rep == 0:
                        work["instructions"] += 3
                    rows.append(dict(graph=graph, solver=solver, rep=rep, mode=mode, features=work,
                                     cpu_ns=LIMIT * factor, start_ns=0, end_ns=LIMIT * factor * 2))
                if solver == NEW:
                    rows.append(dict(graph=graph, solver=solver, rep=rep, mode="native", cpu_ns=LIMIT,
                                     start_ns=0, end_ns=LIMIT * 2))
                    continue
                for boot in BOOTS:
                    status = "Accepted"
                    if (graph, solver) == ("dc-braided", "component_scan"):
                        status = "Time Limit Exceeded"
                    if (graph, solver) == (GRAPHS[0], SOLVERS[0]) and rep == 2 and boot == "repeat":
                        status = "Time Limit Exceeded"
                    def append(limit, role, arm, result):
                        known[boot].append(dict(cell=[graph, solver, limit, role], arm=arm, rep=rep, result=result))
                    native = LIMIT if boot == "primary" else LIMIT * 2
                    append(4000, "full-clock", "native", dict(cpu_time_ns=native, status="Accepted"))
                    append(64, "correct", "native", dict(status=status))
                    measured = dict(complete=True, instructions=LIMIT, rep_breakdown=dict(movs_bytes=0, stos_bytes=4))
                    append(4000, "full-clock", "candidate", dict(work_measurement=measured, status="Accepted"))
    return rows, known


class PanelSummary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows, known = synthetic()
        prices = fit([dict(instructions=LIMIT, cycles=LIMIT / 4, bytes=LIMIT * 2, native_ns=LIMIT)])
        cls.result = score(rows, prices, known, {"training": [dict(graph=g, solver=s) for g, s in TRAIN]})

    def test_separate_native_boots_and_disjoint_holdout_groups(self):
        primary = self.result["known"]["primary"]["groups"]
        self.assertEqual({k: group["fitted_i"]["cells"] for k, group in primary.items()},
                         dict(training=12, tree_known_solvers=4, known_graphs_added_solvers=6,
                              tree_added_solvers=2, historical_holdout=12))
        self.assertEqual(len(self.result["methods"]), 7)
        self.assertEqual(primary["historical_holdout"]["fitted_i"]["within_20_percent"], 12)
        repeat = self.result["known"]["repeat"]["groups"]
        self.assertEqual(repeat["historical_holdout"]["fitted_i"]["median_absolute_error_percent"], 50)
        self.assertEqual(repeat["historical_holdout"]["fitted_i"]["within_20_percent"], 0)
        self.assertEqual(primary["training"]["fitted_i"]["verdicts"]["mixed_native"], 1)
        self.assertEqual(primary["historical_holdout"]["fitted_i"]["verdicts"]["false_AC"], 1)
        self.assertEqual(self.result["fresh"]["methods"]["fitted_i"]["verdicts"]["correct_AC"], 4)

    def test_inclusive_threshold_and_first_vs_median(self):
        case = self.result["counterexample"]
        self.assertEqual(case["methods"]["fitted_i"]["order"], "tie")
        self.assertFalse(case["methods"]["fitted_i"]["both_classified_correctly"])
        matches = self.result["feature_consistency"]["matching_cells"]
        self.assertEqual(matches["primary"], dict(first=0, median=24))
        self.assertEqual(matches["latency_vs_ordinary"], dict(first=0, median=28))
        costs = self.result["meter_cost"]
        self.assertEqual(costs["historical_primary_http"]["ratio_to_native"]["both"]["median"], 4)
        self.assertEqual(costs["fresh_standalone"]["elapsed_ratio_to_native"]["latency"]["median"], 3)
        self.assertEqual(costs["fresh_standalone"]["cells"][0]["cpu_ratio_to_native_by_repetition"]["both"], [4] * 3)


if __name__ == "__main__":
    unittest.main()
