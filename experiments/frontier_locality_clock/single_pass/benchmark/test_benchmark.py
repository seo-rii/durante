from copy import deepcopy
import json
from pathlib import Path
import unittest

from experiments.frontier_locality_clock.single_pass.benchmark import prepare, replay


class SinglePassCost(unittest.TestCase):
    def test_balanced_all_modes_and_counter_disagreement(self):
        reg = json.loads((Path(__file__).parent / 'registration.json').read_bytes())
        expected = json.loads((prepare.LOCALITY / 'predictions.json').read_bytes())
        order = prepare.schedule(reg['cases'])
        self.assertEqual(len({c['family'] for c in reg['cases']}), 6)
        self.assertEqual(sorted(c['scale'] for c in reg['cases']), [2, 2, 11, 11, 41, 41])
        rows = []
        costs = dict(native=5, histogram=50, locality=30, single_pass=40)
        for name, solver, i, mode, arm in order:
            fields = expected[name]
            loc = {k:fields[k] for k in ('reads', 'misses')}
            row = dict(graph=name, solver=solver, mode=mode, arm=arm, rep=i, cpu_ns=costs[mode])
            if mode == 'single_pass':
                row['report'] = dict(locality=loc, queue_visits=fields['queue_visits'], fill_visits=fields['fill_visits'])
            elif mode == 'locality':
                row['report'] = loc
            elif mode == 'histogram':
                row['sites'] = {'16013':fields['queue_visits'], '919126':fields['fill_visits'], '16027':fields['reads']}
            rows.append(row)
        scored = replay.score(rows, reg['cases'])
        self.assertEqual((scored['median_case_single_over_native'], scored['median_case_separate_over_single']), (8, 2))
        broken = deepcopy(rows)
        next(r['report'] for r in broken if r['mode'] == 'single_pass')['queue_visits'] += 1
        with self.assertRaises(AssertionError):
            replay.score(broken, reg['cases'])
