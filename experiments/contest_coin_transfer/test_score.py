import unittest

from experiments.contest_coin_transfer.score import forecasts, score, training


class CoinTransferForecasts(unittest.TestCase):
    def test_unseen_solver_and_public_rounding(self):
        model = training()
        central = dict(instructions=1, movs=1, stos=1, cycles=3, bytes=2)
        forecast = forecasts(model, "frontier", central)
        self.assertEqual(set(forecast), {"public_prices", "shared"})
        self.assertEqual(forecast["public_prices"], 2)
        self.assertEqual(set(model["per_binary"]), {"bundles", "residue"})
        with self.assertRaises(AssertionError):
            forecasts(model, "bundles", central)

    def test_counts_and_forecasts_independent_of_new_native_times(self):
        cases, runs = [], []
        for case in range(4):
            name = "test-" + str(case)
            for solver in ("bundles", "residue", "frontier"):
                cases.append(dict(case=name, problem="3610093", solver=solver, amount_iterations=75000))
                for mode, samples in (("native", 5), ("both", 3)):
                    for rep in range(samples):
                        runs.append(dict(graph=name, solver=solver, mode=mode, rep=rep, cpu_ns=10000,
                                         features=dict(instructions=10, cycles=20, bytes=30, movs=0, stos=0)))
        initial = score(runs, cases)
        for run in runs:
            if run["mode"] == "native":
                run["cpu_ns"] *= 2
        other = score(runs[::-1], cases)
        self.assertEqual([c["forecast_ns"] for c in initial["cells"]], [c["forecast_ns"] for c in other["cells"]])
        self.assertNotEqual(initial["overall"], other["overall"])
        self.assertEqual({k: v["cases"] for k, v in other["overall"].items()},
                         {"public_prices": 12, "shared": 12, "binary_fit": 8, "two_anchors": 8,
                          "bundle_iterations": 4})
