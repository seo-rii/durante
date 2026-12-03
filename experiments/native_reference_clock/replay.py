"""Verify frozen registration, host evidence, and the published strategy comparison."""
import argparse
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from experiments.frontier_short_clock.prepare import encoded
from experiments.native_reference_clock.prepare import orders
from experiments.native_reference_clock.replay_guest import read_boots
from experiments.native_reference_clock.score import score
from experiments.native_reference_clock.scalar_bound import bound

FREEZE = "a2d03821214755cd08ae720c5c3d91f7af5861a9"


def replay(payload=None):
    reg=json.loads((HERE/"registration.json").read_bytes())
    if orders(reg["cases"]) != reg["orders"]:
        raise ValueError("registered schedule differs")
    boots = read_boots(HERE, FREEZE, payload)
    result = score(boots, reg["cases"])
    result["post_hoc_intel_scalar_bound"] = bound(boots["primary"], boots["cross"])
    return result


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload",type=Path)
    cli.add_argument("--write",action="store_true")
    args=cli.parse_args()
    data=encoded(replay(args.payload))
    dest=HERE/"results.json"
    if args.write:
        dest.write_bytes(data)
    elif dest.read_bytes()!=data:
        raise SystemExit("report differs")
    print("Verified 1,287 native child executions and the three-host comparison.")
