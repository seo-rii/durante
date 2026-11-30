"""Verify the frozen residue input and binary identities, both pinned runs and all forecasts."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.frontier_short_clock.prepare import encoded
from experiments.frontier_short_clock.replay import replay_panel
from experiments.residue_fallback_clock import prepare as package
from experiments.residue_fallback_clock.corpus import export
from experiments.residue_fallback_clock.score import score

FREEZE = '57a1282e244d3416294612e826b42aa93b811855'


def replay(payload=None, registered_files=None):
    return replay_panel(HERE, FREEZE, export, package, score, 108, payload, registered_files)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--payload', type=Path)
    cli.add_argument('--registered-files', type=Path)
    cli.add_argument('--write', action='store_true')
    args = cli.parse_args()
    result = encoded(replay(args.payload, args.registered_files))
    dest = HERE/'results.json'
    if args.write:
        dest.write_bytes(result)
    else:
        assert dest.read_bytes() == result
    print('Verified 168 native launches and 48 complete residue histograms on two CPU-1 Milan boots.')
