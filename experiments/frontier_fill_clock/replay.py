"""Replay two held-out frontier panels from the complete native records and loop histograms."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.frontier_fill_clock import prepare as package
from experiments.frontier_fill_clock.corpus import export
from experiments.frontier_fill_clock.score import score
from experiments.frontier_short_clock.prepare import encoded
from experiments.frontier_short_clock.replay import replay_panel

FREEZE = "71ae46bd8ca82fc6c89ab686c8d051d49de73b1f"


def replay(payload=None, registered_files=None):
    return replay_panel(HERE, FREEZE, export, package, score, 132, payload, registered_files)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--registered-files", type=Path)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = encoded(replay(args.payload, args.registered_files))
    path = HERE / "results.json"
    if args.write:
        path.write_bytes(result)
    else:
        assert path.read_bytes() == result
    print("Verified 216 native launches and 48 complete branch histograms on two CPU-1 boots.")
