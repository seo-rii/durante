import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

from corpus import cases, coins_input, distance_sum, edit_distance, export


HERE = Path(__file__).resolve().parent
REGISTERED = HERE.parent / 'operand_state_cost' / 'direct' / 'registration.json'


class ContestSizeCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = cases()
        files = json.loads(REGISTERED.read_bytes())['files']
        cls.registered = {row['file']: row['sha256'] for row in files}

    def test_three_sizes_share_inputs_across_two_solvers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            export(root, self.catalog)
            manifest = json.loads((root / 'corpus.json').read_bytes())['cases']
            self.assertEqual(len(manifest), 18)
            input_hashes = set()
            for family, solvers in [('paths', ['radix', 'block8']),
                                    ('edit', ['block-myers', 'one-row']),
                                    ('coins', ['residue', 'bundles'])]:
                sizes = []
                for level in ('small', 'medium', 'large'):
                    name = f'{family}-{level}'
                    rows = [r for r in manifest if r['case'] == name]
                    self.assertEqual([r['solver'] for r in rows], solvers)
                    self.assertEqual({r['size'] for r in rows}, {level})
                    data = (root / 'inputs' / name).read_bytes()
                    digest = hashlib.sha256(data).hexdigest()
                    self.assertEqual({r['input_sha256'] for r in rows}, {digest})
                    answer = self.catalog[name]['expected_stdout'].encode()
                    self.assertEqual({r['stdout_sha256'] for r in rows},
                                     {hashlib.sha256(answer).hexdigest()})
                    input_hashes.add(digest)
                    sizes.append(rows[0]['input_size'])
                self.assertLess(sizes[0], sizes[1])
                self.assertLess(sizes[1], sizes[2])
            self.assertEqual(len(input_hashes), 9)
            previous = {h for path, h in self.registered.items() if path.startswith('inputs/')}
            self.assertTrue(previous.isdisjoint(input_hashes))

    def test_known_distances_and_shortest_path_encoding(self):
        self.assertEqual(edit_distance('kitten', 'sitting'), 3)
        self.assertEqual(edit_distance('', 'abcd'), 4)
        # Without extra edges, the four directed cycle weights are 1..1.
        self.assertEqual(distance_sum(4, 0, 1, 7), 6)
        # Calibration case from the existing registered public input and stdout.
        self.assertEqual(distance_sum(20011, 40009, 15, 728489), 1313518)

    def test_coin_certificate_against_dynamic_program(self):
        for largest in (101, 449):
            stdin, answer = coins_input(largest)
            target, count, *coins = map(int, stdin.split())
            self.assertEqual(count, len(coins))
            best = [0] + [target + 1] * target
            for coin in coins:
                for amount in range(coin, target + 1):
                    best[amount] = min(best[amount], best[amount - coin] + 1)
            self.assertEqual(best[-1], answer)

    @unittest.skipUnless(os.environ.get('DURANTE_CONTEST_PAYLOAD'),
                         'set DURANTE_CONTEST_PAYLOAD to the registered aonohako ELF archive')
    def test_sealed_elf_outputs(self):
        with tarfile.open(os.environ['DURANTE_CONTEST_PAYLOAD']) as archive:
            solvers = sorted({s for row in self.catalog.values() for s in row['solvers']})
            for solver in solvers:
                path = f'bin/{solver}'
                executable = archive.extractfile(path).read()
                self.assertEqual(hashlib.sha256(executable).hexdigest(), self.registered[path])
                # Anonymous executable storage also works in a noexec fixture worktree.
                with os.fdopen(os.memfd_create(solver), 'wb') as binary:
                    binary.write(executable)
                    binary.flush()
                    fd = binary.fileno()
                    for case, row in self.catalog.items():
                        if solver in row['solvers']:
                            with self.subTest(case=case, solver=solver):
                                run = subprocess.run(
                                    [f'/proc/self/fd/{fd}'], pass_fds=(fd,), check=True,
                                    input=row['stdin'].encode(), capture_output=True, timeout=20,
                                )
                                self.assertEqual(run.stdout, row['expected_stdout'].encode())


if __name__ == '__main__':
    unittest.main()
