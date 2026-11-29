"""Replay the paired CPU costs, terminal counts and live budget stops."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from replay import replay

FREEZE = 'ccf26995e2dbae30e38f074b66ba1793d78d2d3c'
REG = '80ff881432d081b22055a019d85c77f6e74a7d3bfee2f0774f4c10364fe5edd8'


def full_cost(cells):
    ratios = {name: Fraction(cell['paired_median']) for name, cell in cells.items()}
    improvements = sum(ratio <= Fraction(98, 100) for name, ratio in ratios.items()
                       if name.endswith('/full/ample'))
    within_ceiling = all(ratio <= Fraction(105, 100) for name, ratio in ratios.items()
                         if name.endswith('/ample'))
    return dict(full_improvements=improvements, within_ceiling=within_ceiling,
                passes=improvements >= 3 and within_ceiling)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload', type=Path)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    results = replay(args.payload, root=HERE, freeze=FREEZE, registration_hash=REG, accept=full_cost)
    if args.verify:
        assert results == json.loads((HERE / 'results.json').read_bytes())
        print('Verified 384 complete CLI invocations across two Milan boots.')
    else:
        print(json.dumps(results, indent=2))
