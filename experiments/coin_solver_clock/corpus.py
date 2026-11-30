"""Twelve shared ordinary inputs exercising four different minimum-coin solver paths."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from math import gcd
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.frontier_short_clock.corpus import optimum

BASE_TARGET = 180_123
SCALES = (1, 3, 7)
SOLVERS = ('frontier', 'bundles', 'residue')


def inventories(scale):
    target = BASE_TARGET * scale
    largest = 2500 * scale
    return {
        'gcd-rejected': (2, 14, 38, 126, 514, 2050),
        'target-coin': (target, 2, 13, 101, 509, 2047),
        'normalized': (3, 27, 69, 123, 237, 447),
        'fallback': (1, 4, 11, 37, largest - 1, largest),
    }


@lru_cache(maxsize=None)
def cases():
    rows = []
    for scale in SCALES:
        target = BASE_TARGET * scale
        for family, coins in inventories(scale).items():
            # GCD divisibility is a necessary condition for any integer combination.
            divisor = gcd(*coins)
            if target % divisor:
                answer = -1
            elif target in coins:
                answer = 1
            else:
                answer = optimum(target // divisor, tuple(c // divisor for c in coins))
            stdin = f'{target} {len(coins)}\n' + ' '.join(map(str, coins)) + '\n'
            expected = f'{answer}\n'
            record = dict(case=f'coin-{family}-x{scale}', family=family, scale=scale, split='holdout',
                          problem='3610093', target=target, stdin=stdin, expected_stdout=expected,
                          input_sha256=sha256(stdin.encode()).hexdigest(), stdout_sha256=sha256(expected.encode()).hexdigest())
            rows.extend(dict(record, solver=solver) for solver in SOLVERS)
    return rows


def export(directory):
    inputs = directory / 'inputs'
    inputs.mkdir(parents=True, exist_ok=True)
    records = []
    for row in cases():
        if row['solver'] == SOLVERS[0]:
            (inputs / row['case']).write_bytes(row['stdin'].encode())
        records.append({k:v for k,v in row.items() if k not in ('stdin', 'expected_stdout')})
    (directory / 'corpus.json').write_text(json.dumps(dict(cases=records), sort_keys=True, indent=2) + '\n')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('directory', type=Path)
    export(cli.parse_args().directory)
