"""Rebuild the registered corpus and score both boots from the complete guest records."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.frontier_locality_clock import prepare as package
from experiments.frontier_locality_clock.corpus import export
from experiments.frontier_locality_clock.observation import parse_report
from experiments.frontier_locality_clock.score import score
from experiments.frontier_short_clock.prepare import encoded
from experiments.frontier_short_clock.replay import replay_panel

FREEZE = "c0db21b178829e7a5a81f4a9b706555b37117718"


def locality_row(row, read):
    assert "features" not in row
    name = f't{row["index"]:03d}/locality.json'
    raw = read(name)
    assert sha256(raw).hexdigest() == row["locality_sha256"]
    row["locality"] = parse_report(raw, row["pid"])
    return [name]


def replay(payload=None, registered_files=None):
    return replay_panel(HERE, FREEZE, export, package, score, 234, payload, registered_files,
                        extra_readers={"locality": locality_row})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--registered-files", type=Path)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    results = encoded(replay(args.payload, args.registered_files))
    target = HERE / "results.json"
    if args.write:
        target.write_bytes(results)
    else:
        assert target.read_bytes() == results
    print("Verified 324 native launches, 72 histograms and 72 locality reports from two CPU-1 boots.")
