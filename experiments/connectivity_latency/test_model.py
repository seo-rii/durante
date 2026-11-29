import unittest

from model import fit, predict


def row(instructions, cycles, size, native_ns):
    return dict(instructions=instructions, cycles=cycles, bytes=size, native_ns=native_ns)


class ClockFit(unittest.TestCase):
    def test_relative_error_and_no_intercept(self):
        # Minimize (p/2 - 1)^2 + (p/4 - 1)^2 at p = 2.4.
        models = fit([row(1, 4, 0, 2), row(1, 4, 0, 4)])
        self.assertEqual(set(models), {"fitted_i", "fitted_cycles", "fitted_bytes",
                                       "fitted_i_bytes", "fitted_cycles_bytes"})
        self.assertEqual(models["fitted_i"], {"instructions": 2.4, "cycles": 0, "bytes": 0})
        self.assertEqual(models["fitted_bytes"]["bytes"], 0)
        self.assertEqual(models["fitted_cycles_bytes"]["cycles"], 0.6)
        result = predict(models, dict(instructions=0, cycles=0, bytes=0, movs=0, stos=0))
        self.assertTrue(all(value == 0 for value in result.values()))

    def test_interior_recovers_both_nonnegative_coefficients(self):
        data = [row(i, i / 2, b, 3 * i + 7 * b) for i, b in ((1, 5), (3, 9), (5, 1), (8, 3))]
        models = fit(data)
        self.assertEqual(models["fitted_i_bytes"], {"instructions": 3, "cycles": 0, "bytes": 7})
        self.assertEqual(models["fitted_cycles_bytes"], {"instructions": 0, "cycles": 6, "bytes": 7})
        predicted = predict(models, dict(instructions=12, cycles=6, bytes=4, movs=0, stos=0))
        self.assertEqual(predicted["fitted_cycles_bytes"], 64)

    def test_boundary_negative_unconstrained_price_and_collinearity(self):
        # The unconstrained I,bytes fit has prices 3,-1. Refit on the feasible axis.
        models = fit([row(1, 1, 0, 3), row(1, 1, 1, 2)])
        self.assertEqual(models["fitted_i_bytes"], models["fitted_i"])
        self.assertAlmostEqual(models["fitted_i_bytes"]["instructions"], 30 / 13)
        models = fit([row(30, 5, 10, 40), row(90, 15, 30, 120)])
        self.assertEqual(models["fitted_cycles_bytes"], models["fitted_cycles"])
        models = fit([row(0, 0, 1, 4), row(0, 0, 3, 12)])
        self.assertEqual(models["fitted_i_bytes"], models["fitted_bytes"])

    def test_fixed_prices_reproduce_aonohako_228_tree_rebuild(self):
        readings = dict(instructions=627085104, cycles=0, bytes=0, movs=0, stos=1984)
        expected = {"fixed_444139": 278513833., "fixed_178282": 111798341.}
        self.assertEqual(predict({}, readings), expected)
        readings.update(movs=1983, stos=1)
        self.assertEqual(predict({}, readings), expected)

    def test_invalid_training_data(self):
        for rows in ([], [row(0, 0, 0, 0)], [row(1, -1, 1, 1)]):
            with self.assertRaises(ValueError):
                fit(rows)


if __name__ == "__main__":
    unittest.main()
