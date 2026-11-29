"""Regression tests for calibration provenance, extrapolation and coverage."""
import unittest

from experiments.contest_shape_clock.corpus import operation_counts
from experiments.contest_shape_clock.score import history, project, score


class ForecastTests(unittest.TestCase):
    def test_extrapolation(self):
        self.assertEqual(project(3, [(1, 10), (2, 30)]), (50, 2))
        with self.assertRaises(ValueError):
            project(1, [(2, 10), (2, 30)])

    def test_native_outcomes_do_not_change_forecasts(self):
        cases, rows = [], []
        for (name, solver), _ in operation_counts().items():
            if name in {"paths-small", "paths-large", "coins-small", "coins-large"}:
                continue
            family, companion, problem = (("block8", "radix", "20011") if solver == "block8"
                                           else ("bundles", "residue", "3610093"))
            for s in [family, companion]:
                cases.append(dict(case=name, solver=s, problem=problem))
                for mode, count in [("native", 5), ("both", 3)]:
                    for rep in range(count):
                        row = dict(graph=name, solver=s, rep=rep, mode=mode, cpu_ns=100)
                        if mode == "both":
                            row["features"] = dict(instructions=100, cycles=30, bytes=20, movs=0, stos=0)
                        rows.append(row)
        before = score(rows, cases)
        for row in rows:
            if row["mode"] == "native":
                row["cpu_ns"] *= 10
        after = score(list(reversed(rows)), cases)
        for earlier, later in zip(before["cells"], after["cells"]):
            self.assertEqual(earlier["forecast_ns"], later["forecast_ns"])
            self.assertNotEqual(earlier["signed_relative_error"], later["signed_relative_error"])
        self.assertEqual({k: v["cases"] for k, v in after["overall"].items()},
                         {"pooled": 16, "ladder_affine": 16, "ladder_cycles_bytes": 16,
                          "unseen_cycles_bytes": 16, "anchored_work": 16, "anchored_operations": 8})
        with self.assertRaises(AssertionError):
            score(rows[:-1], cases)

    def test_calibration(self):
        models, _, cells = history()
        self.assertEqual(cells["block8", "large"]["median_native_ns"], 54860000)
        self.assertGreater(models["prices"]["cycles"], 0)
