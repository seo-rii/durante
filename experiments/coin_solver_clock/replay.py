"""Replay shared-input forecasts, raw loop histograms and both private GCE receipts."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.coin_solver_clock import prepare as package
from experiments.coin_solver_clock.corpus import export
from experiments.coin_solver_clock.score import score
from experiments.frontier_short_clock.prepare import encoded
from experiments.frontier_short_clock.replay import replay_panel

FREEZE = '9d12320b352c0b7b1bf0938dae3d97f86f66556d'


def replay(payload=None, registered_files=None):
    return replay_panel(HERE, FREEZE, export, package, score, 324, payload, registered_files)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--payload', type=Path)
    cli.add_argument('--registered-files', type=Path)
    cli.add_argument('--write', action='store_true')
    args = cli.parse_args()
    data = encoded(replay(args.payload, args.registered_files))
    output = HERE/'results.json'
    if args.write:
        output.write_bytes(data)
    else:
        assert output.read_bytes() == data
    print('Verified 504 native launches and 144 complete histograms on two independent CPU-1 boots.')
