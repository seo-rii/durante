"""Validate every native trial, terminal/live counter pair and loop-site profile on both boots."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_loop_clock.guest import parse_histogram, schedule
from experiments.contest_loop_clock.prepare import digest, encoded, manifest, prepare
from experiments.contest_loop_clock.score import score
from experiments.contest_shape_clock.replay import verify_boots

FREEZE = "623e885a6932108ebd9dfbdaaa8540a97bfa605d"


def histogram_row(row, read):
    assert "features" not in row
    path = f't{row["index"]:03d}/histogram.json'
    raw = read(path)
    assert digest(raw) == row["histogram_sha256"]
    row["sites"] = parse_histogram(raw, row["pid"])
    return [path]


def replay(payload=None, previous_payload=None, client=None):
    if (previous_payload is None) != (client is None):
        raise ValueError("A rebuild needs both the original coin-transfer archive and the loop-profile library.")
    reg = json.loads((HERE / "registration.json").read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run([sys.executable, "-B", HERE / "corpus.py", root], check=True)
        expected, _, _ = manifest(root)
        assert expected == {k: v for k,v in reg.items() if k != "archive_sha256"}
        if previous_payload is not None:
            assert prepare(previous_payload, client, root, root / "rebuilt.tar.gz") == reg
    return verify_boots(HERE, FREEZE, reg, schedule(reg["cases"]), payload, score,
                        expected_trials=188, extra_readers={"histogram": histogram_row})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for flag in ("--payload", "--previous-payload", "--client"):
        cli.add_argument(flag, type=Path)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = encoded(replay(args.payload, args.previous_payload, args.client))
    path = HERE / "results.json"
    if args.write:
        path.write_bytes(result)
    else:
        assert path.read_bytes() == result
    print("Verified 376 launches including 124 loop histograms and 72 combined reports on two pinned boots.")
