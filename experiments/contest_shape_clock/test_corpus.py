import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import unittest

from corpus import (HERE, block8_comparisons, bundle_iterations, cases, minimum_coins,
                    operation_counts)


class ShapeCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = cases()
        cls.prior = json.loads((HERE.parent / 'contest_size_clock/registration.json').read_bytes())

    def test_crossed_dimensions_and_fresh_inputs(self):
        self.assertEqual(len(self.panel), 8)
        graphs, coin_inputs = {}, {}
        hashes = {hashlib.sha256(row['stdin'].encode()).hexdigest() for row in self.panel.values()}
        self.assertEqual(len(hashes), 8)
        self.assertTrue(hashes.isdisjoint(r['input_sha256'] for r in self.prior['cases']))
        for row in self.panel.values():
            self.assertEqual(len(row['solvers']), 2)
            self.assertGreater(int(row['expected_stdout']), 1)
            values = tuple(map(int, row['stdin'].split()))
            if row['family'] == 'paths':
                graphs[row['shape']] = values
            else:
                coin_inputs[row['shape']] = values
        self.assertEqual({(n, seed) for n, _, _, seed in graphs.values()}, {(12011, 0x91e10da5)})
        self.assertEqual({(e, w) for _, e, w, _ in graphs.values()},
                         {(e, w) for e in (12011 // 4, 8 * 12011) for w in (3, 1023)})
        for scale in ('small', 'large'):
            spread, clustered = (coin_inputs[f'{scale}-{name}'] for name in ('spread', 'clustered'))
            self.assertEqual(spread[:2], clustered[:2])
            self.assertEqual(spread[1], 6)
            self.assertEqual(spread[-1], clustered[-1])
            # 1008 = 10*96 + 2*24. Fill the remaining count with maximum coins.
            target = clustered[0]
            count = (target + 3018) // 3019
            self.assertIn(3019 - 96, clustered[2:])
            self.assertIn(3019 - 24, clustered[2:])
            self.assertEqual(target, 10 * (3019 - 96) + 2 * (3019 - 24) + (count - 12) * 3019)
            self.assertEqual(int(self.panel[f'coins-{scale}-clustered']['expected_stdout']), count)
            self.assertGreater(int(self.panel[f'coins-{scale}-spread']['expected_stdout']), count)
        self.assertEqual(coin_inputs['small-spread'][2:], coin_inputs['large-spread'][2:])
        self.assertEqual(coin_inputs['small-clustered'][2:], coin_inputs['large-clustered'][2:])

    def test_source_work_matches_enumeration(self):
        for target in range(1, 60):
            coins = [1, 5, 11]
            visits = 0
            for coin in coins:
                remaining = target // coin
                group = 1
                while remaining:
                    count = min(group, remaining)
                    visits += len(range(target, count * coin - 1, -1))
                    remaining -= count
                    group *= 2
            self.assertEqual(bundle_iterations(target, coins), visits)
        self.assertEqual(minimum_coins(6, (1, 3, 4)), 2)
        self.assertEqual(minimum_coins(7, (4, 6)), -1)
        self.assertEqual(block8_comparisons(17), 18 * 2)
        counts = operation_counts()
        self.assertEqual(len(counts), 12)
        for name, row in self.panel.items():
            self.assertGreater(counts[name, row['solvers'][0]], 0)
        for prefix, solver in [('paths', 'block8'), ('coins', 'bundles')]:
            self.assertLess(counts[f'{prefix}-small', solver], counts[f'{prefix}-large', solver])

    @unittest.skipUnless(os.environ.get('DURANTE_CONTEST_PAYLOAD'), 'set DURANTE_CONTEST_PAYLOAD to #161')
    def test_registered_binaries(self):
        registered = {r['file']: r['sha256'] for r in self.prior['files']}
        with tarfile.open(os.environ['DURANTE_CONTEST_PAYLOAD']) as archive:
            for solver in ('block8', 'radix', 'bundles', 'residue'):
                name = f'bin/{solver}'
                data = archive.extractfile(name).read()
                self.assertEqual(hashlib.sha256(data).hexdigest(), registered[name])
                with os.fdopen(os.memfd_create(solver), 'wb') as binary:
                    binary.write(data)
                    binary.flush()
                    for case, row in self.panel.items():
                        if solver in row['solvers']:
                            with self.subTest(case=case, solver=solver):
                                fd = binary.fileno()
                                run = subprocess.run([f'/proc/self/fd/{fd}'], pass_fds=(fd,),
                                                     input=row['stdin'].encode(), capture_output=True,
                                                     check=True, timeout=20)
                                self.assertEqual(run.stdout, row['expected_stdout'].encode())


if __name__ == '__main__':
    unittest.main()
