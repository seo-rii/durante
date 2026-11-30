from collections import Counter
from hashlib import sha256
import heapq
import json
from math import gcd
from pathlib import Path
import unittest

from experiments.coin_solver_clock import corpus, prepare
from experiments.frontier_short_clock.test_corpus import frontier


def residue_path(target, denominations):
    """Find the least deficit and amount for the target residue without running the ELF."""
    coins = sorted(set(c for c in denominations if c <= target))
    divisor = gcd(*coins)
    if target % divisor:
        return 'gcd-rejected', 0
    coins = [c//divisor for c in coins]
    target //= divisor
    mod = coins[-1]
    if target == mod:
        return 'target-coin', 0
    queue = [(0, 0, 0)]
    best = {0:(0, 0)}
    while queue:
        deficit, amount, r = heapq.heappop(queue)
        if best[r] != (deficit, amount):
            continue
        if r == target % mod:
            if amount > target:
                return 'fallback', sum(target - c + 1 for c in coins)
            return 'normalized', 0
        for coin in coins[:-1]:
            nr = (r+coin) % mod
            cost = deficit+mod-coin, amount+coin
            if nr not in best or cost < best[nr]:
                best[nr] = cost
                heapq.heappush(queue, (*cost, nr))
    raise AssertionError('normalized inventories must span all residues')


class SharedInputs(unittest.TestCase):
    def test_independent_answers_paths_and_unseen_input_hashes(self):
        rows = corpus.cases()
        self.assertEqual(len(rows), 36)
        hashes = {r['input_sha256'] for r in rows}
        self.assertEqual(len(hashes), 12)
        parent = Path(corpus.__file__).resolve().parents[1]
        for study in ('contest_loop_clock','frontier_short_clock','frontier_fill_clock','frontier_locality_clock'):
            old = json.loads((parent/study/'registration.json').read_bytes())['cases']
            self.assertTrue(hashes.isdisjoint(r['input_sha256'] for r in old))
        for r in rows[::3]:
            target, count, *coins = map(int,r['stdin'].split())
            self.assertEqual((count,len(set(coins)),target),(6,6,r['target']))
            self.assertEqual(r['input_sha256'],sha256(r['stdin'].encode()).hexdigest())
            actual, _ = frontier(target,coins)
            self.assertEqual(f'{actual}\n',r['expected_stdout'])
            mode, fallback_visits = residue_path(target,coins)
            self.assertEqual(mode,r['family'])
            self.assertEqual(fallback_visits > 0, r['family']=='fallback')
            if mode == 'normalized':
                self.assertEqual(gcd(*coins),3)
            members = [m for m in rows if m['case']==r['case']]
            self.assertEqual({m['solver'] for m in members},set(corpus.SOLVERS))
            self.assertTrue(all((m['input_sha256'],m['stdout_sha256'])==(r['input_sha256'],r['stdout_sha256']) for m in members))

    def test_balanced_pinned_schedule(self):
        rows = corpus.cases()
        order = prepare.schedule(rows)
        self.assertEqual(len(order),len(set(order)))
        self.assertEqual(len(order),324)
        for group in range(9):
            self.assertEqual(len({r[:2] for r in order[group*36:(group+1)*36]}),36)
        counts = Counter((r[0],r[1],r[3]) for r in order)
        for row in rows:
            self.assertEqual([counts[row['case'],row['solver'],m] for m in ('native','histogram')],[7,2])
