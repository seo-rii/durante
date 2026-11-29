import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_shape_clock.ladder import fit_cycles_bytes, ladder_models


def observation(cycles, byte_count, native):
    return dict(median_native_ns=native, features=dict(cycles=[cycles + 50, cycles, cycles],
                                                      bytes=[byte_count, byte_count + 100, byte_count]))


class SizeLadderFits(unittest.TestCase):
    def test_positive_solution_boundary_and_singular_designs(self):
        design = [(1, 8), (2, 7), (4, 2), (5, 9), (9, 1)]
        fit = fit_cycles_bytes([observation(c, b, 7 + 3 * c + 5 * b) for c, b in design])
        self.assertEqual(fit, {'offset_ns': 7, 'cycles': 3, 'bytes': 5})
        fit = fit_cycles_bytes([observation(c, 0, 10 - c) for c in (1, 2, 5)])
        self.assertEqual(fit['cycles'], 0)
        self.assertEqual(fit['bytes'], 0)
        # The intercept-only relative-error optimum, distinct from mean(9, 8, 5).
        self.assertAlmostEqual(fit['offset_ns'], sum(1/t for t in (9, 8, 5)) /
                               sum(1/t**2 for t in (9, 8, 5)))
        fit = fit_cycles_bytes([observation(c, 2 * c, 4 * c) for c in (1, 2, 3, 5)])
        self.assertEqual(fit['offset_ns'], 0)
        self.assertEqual(fit['cycles'] + 2 * fit['bytes'], 4)

    def test_primary_cells_and_leave_one_problem_out(self):
        raw = (HERE.parent / 'contest_size_clock/results.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         '8d976525b454ac22fd08eca632131cb07d0394587a54c8c17f19fb33eea17569')
        cells = json.loads(raw)['cells']
        result = ladder_models(cells)
        self.assertEqual(result, ladder_models(cells[::-1]))
        for problem, original in result['unseen_cycles_bytes'].items():
            changed = copy.deepcopy(cells)
            for cell in changed:
                if cell['problem'] == problem:
                    cell['median_native_ns'] *= 3
            retrained = ladder_models(changed)
            self.assertEqual(retrained['unseen_cycles_bytes'][problem], original)
            self.assertNotEqual(retrained['ladder_cycles_bytes'], result['ladder_cycles_bytes'])
        with self.assertRaises(ValueError):
            ladder_models(cells[:-1] + [cells[0]])


if __name__ == '__main__':
    unittest.main()
