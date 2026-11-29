import unittest

from check import full_cost


class AcceptanceTests(unittest.TestCase):
    def test_full_workloads_and_ample_regression_ceiling(self):
        cells = {f'{i}/{size}/ample': {'paired_median': '1'}
                 for i in range(4) for size in ('full', 'tiny')}
        for i in range(3):
            cells[f'{i}/full/ample']['paired_median'] = '0.98'
        cells['0/full/tight'] = {'paired_median': '2'}
        self.assertTrue(full_cost(cells)['passes'])
        cells['0/tiny/ample']['paired_median'] = '1.051'
        self.assertFalse(full_cost(cells)['passes'])
        cells['0/tiny/ample']['paired_median'] = '1.05'
        cells['0/full/ample']['paired_median'] = '0.981'
        self.assertFalse(full_cost(cells)['passes'])
