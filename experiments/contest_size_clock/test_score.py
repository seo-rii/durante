import unittest

from score import PROBLEMS, SIZES, affine, frozen_models, score


class PriceTests(unittest.TestCase):
    def test_nonnegative_relative_fit(self):
        self.assertEqual(affine([(1, 13), (2, 16), (5, 25)]), {"offset_ns": 10, "scale": 3})
        self.assertEqual(affine([(3, 20), (6, 10)])["scale"], 0)
        self.assertEqual(affine([(2, 1), (10, 9)])["offset_ns"], 0)
        self.assertEqual(affine([(7, 14)]), {"offset_ns": 0, "scale": 2})
        for bad in ([], [(0, 2)], [(3, 0)]):
            with self.assertRaises(ValueError):
                affine(bad)

    def test_held_out_problems_and_endpoints(self):
        models = frozen_models()
        self.assertEqual(set(models["held_out"]), set(PROBLEMS))
        self.assertEqual(len(models["same_binary"]), 6)
        cases, rows = [], []
        for problem, solvers in PROBLEMS.items():
            for solver in solvers:
                for i, size in enumerate(SIZES):
                    case = problem + "-" + size
                    cases.append(dict(case=case, solver=solver, size=size, problem=problem))
                    for rep in range(5):
                        rows.append(dict(graph=case, solver=solver, mode="native", rep=rep, cpu_ns=100*(i+1)))
                    for rep in range(3):
                        features = dict(instructions=10*(i+1), movs=0, stos=48, cycles=i+1, bytes=i+1)
                        rows.append(dict(graph=case, solver=solver, mode="both", rep=rep, cpu_ns=400,
                                         features=features))
        initial = score(rows, cases)
        self.assertEqual(len(initial["cells"]), 18)
        self.assertAlmostEqual(initial["medium_from_endpoints"]["bundles"]["estimate_ns"], 200)
        for r in rows:
            if r["graph"].endswith("medium") and r["mode"] == "native":
                r["cpu_ns"] = 123456
        rerun = score(list(reversed(rows)), cases)
        for a, b in zip(initial["cells"], rerun["cells"]):
            self.assertEqual(a["forecast_ns"], b["forecast_ns"])
        self.assertEqual(initial["medium_from_endpoints"]["bundles"]["estimate_ns"],
                         rerun["medium_from_endpoints"]["bundles"]["estimate_ns"])
        self.assertGreater(abs(rerun["medium_from_endpoints"]["bundles"]["error"]), .9)
        with self.assertRaises(AssertionError):
            score(rows[:-1], cases)


if __name__ == "__main__":
    unittest.main()
