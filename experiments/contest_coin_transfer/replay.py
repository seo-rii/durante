"""Validate both native/combined coin-study boots and reproduce the registered forecasts."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_coin_transfer.guest import schedule
from experiments.contest_coin_transfer.prepare import encoded, manifest, prepare
from experiments.contest_coin_transfer.score import score
from experiments.contest_shape_clock.replay import verify_boots

FREEZE = "be413393052d9f3f3210ce106e7647c68789ce01"


def replay(payload=None, previous_payload=None, aonohako_payload=None):
    if (previous_payload is None) != (aonohako_payload is None):
        raise ValueError("Rebuilding requires both the shape and Aonohako #230 payloads.")
    reg = json.loads((HERE / "registration.json").read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        supplied = root / "corpus"
        subprocess.run([sys.executable, "-B", HERE / "corpus.py", supplied], check=True)
        expected, _, _ = manifest(supplied)
        assert expected == {k: v for k, v in reg.items() if k != "archive_sha256"}
        if previous_payload is not None:
            assert prepare(previous_payload, aonohako_payload, supplied, root / "rebuilt.tar.gz") == reg
    return verify_boots(HERE, FREEZE, reg, schedule(reg["cases"]), payload, score)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--payload", "--previous-payload", "--aonohako-payload"):
        parser.add_argument(flag, type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = encoded(replay(args.payload, args.previous_payload, args.aonohako_payload))
    target = HERE / "results.json"
    if args.write:
        target.write_bytes(result)
    else:
        assert result == target.read_bytes()
    print("Verified 120 native launches and 72 combined counter/live reports across two coin-study boots.")
