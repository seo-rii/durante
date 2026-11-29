"""Controlled graph density/weight and coin target/inventory panels for the #161 ELFs."""
import argparse
from array import array
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_size_clock import corpus as sizes

GRAPH_VERTICES = 12011
GRAPH_SEED = 0x91e10da5
INVENTORIES = {
    'spread': (1, 13, 73, 181, 907, 3019),
    'clustered': (2923, 2955, 2979, 2995, 3011, 3019),
}
SOLVERS = {'paths': ('block8', 'radix'), 'coins': ('bundles', 'residue')}
PROBLEMS = {'paths': '20011', 'coins': '3610093'}


def inputs():
    """All graph pairs share the same generator draws before weight reduction."""
    for density, extra in [('sparse', GRAPH_VERTICES // 4), ('dense', 8 * GRAPH_VERTICES)]:
        for costs, maximum in [('narrow', 3), ('wide', 1023)]:
            shape = f'{density}-{costs}'
            args = (GRAPH_VERTICES, extra, maximum, GRAPH_SEED)
            yield 'paths', shape, ' '.join(map(str, args)) + '\n'
    for scale, quotient in [('small', 47), ('large', 387)]:
        # Both targets have the same residue modulo the common maximum coin.
        target = quotient * 3019 - 1008
        for inventory, coins in INVENTORIES.items():
            yield 'coins', f'{scale}-{inventory}', (
                f'{target} {len(coins)}\n' + ' '.join(map(str, coins)) + '\n')


def minimum_coins(target, coins):
    """Exact unbounded knapsack over amounts, independent of both submitted solvers."""
    missing = target + 1
    best = array('i', [missing]) * (target + 1)
    best[0] = 0
    for coin in coins:
        for amount in range(coin, target + 1):
            candidate = best[amount - coin] + 1
            if candidate < best[amount]:
                best[amount] = candidate
    return best[target] if best[target] != missing else -1


def cases():
    result = {}
    for family, shape, stdin in inputs():
        values = list(map(int, stdin.split()))
        if family == 'paths':
            answer = sizes.distance_sum(*values)
        else:
            target, count, *coins = values
            assert len(coins) == count
            answer = minimum_coins(target, coins)
        result[f'{family}-{shape}'] = dict(family=family, problem=PROBLEMS[family], shape=shape,
                                          stdin=stdin, expected_stdout=f'{answer}\n',
                                          solvers=list(SOLVERS[family]))
    return result


def block8_comparisons(vertices):
    """Only the top-level min_element: the cycle settles n vertices, plus one final scan."""
    blocks = (vertices + 7) // 8
    return (vertices + 1) * (blocks - 1)


def bundle_iterations(target, coins):
    """Exact executions of the descending amount loop on the registered coin inputs.

    A denomination contributes bit_length(target // coin) bundles. Their coin
    multiplicities sum to target // coin, including the final partial bundle.
    Each bundle with multiplicity k visits target + 1 - k * coin amounts.
    """
    return sum((target // coin).bit_length() * (target + 1) - (target // coin) * coin
               for coin in coins)


def operation_counts():
    """Source-level work on all crossed inputs and the exact #161 fitting endpoints."""
    result = {}
    for family, shape, stdin in inputs():
        values = list(map(int, stdin.split()))
        key = f'{family}-{shape}'
        if family == 'paths':
            result[key, 'block8'] = block8_comparisons(values[0])
        else:
            result[key, 'bundles'] = bundle_iterations(values[0], values[2:])

    registration = json.loads((HERE.parent / 'contest_size_clock/registration.json').read_bytes())
    for row in registration['cases']:
        if row['size'] not in ('small', 'large') or row['solver'] not in ('block8', 'bundles'):
            continue
        if row['solver'] == 'block8':
            stdin, _ = sizes.paths_input(row['input_size'])
            count = block8_comparisons(int(stdin.split()[0]))
        else:
            stdin, _ = sizes.coins_input(row['input_size'])
            target, _, *coins = map(int, stdin.split())
            count = bundle_iterations(target, coins)
        if sha256(stdin.encode('ascii')).hexdigest() != row['input_sha256']:
            raise ValueError(f"historical fixture changed: {row['case']}")
        result[row['case'], row['solver']] = count
    return result


def export(directory):
    folder = directory / 'inputs'
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, case in cases().items():
        data = case['stdin'].encode('ascii')
        (folder / name).write_bytes(data)
        for solver in case['solvers']:
            rows.append(dict(case=name, problem=case['problem'], solver=solver, shape=case['shape'],
                             input_sha256=sha256(data).hexdigest(),
                             stdout_sha256=sha256(case['expected_stdout'].encode('ascii')).hexdigest()))
    (directory / 'corpus.json').write_text(json.dumps({'cases': rows}, sort_keys=True, indent=2) + '\n',
                                          encoding='ascii')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output_directory', type=Path)
    export(parser.parse_args().output_directory)
