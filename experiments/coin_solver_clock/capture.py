"""Reproduce the registered blind forecasts using one complete histogram per submitted input and binary."""
import argparse
from hashlib import sha256
import io
import json
from math import gcd
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.coin_solver_clock.corpus import cases
from experiments.coin_solver_clock.estimate_input import measure
from experiments.coin_solver_clock.model import load_model


def capture(executables, runtime):
    model = load_model()
    forecasts = {}
    for row in cases():
        solver, case = row["solver"], row["case"]
        digest, = (d for d, identity in model["solvers"].items() if identity["solver"] == solver)
        data = row["stdin"].encode()
        gold = row["expected_stdout"].encode()
        if (sha256(data).hexdigest(), sha256(gold).hexdigest()) != (row["input_sha256"], row["stdout_sha256"]):
            raise ValueError(f"input or oracle bytes changed: {case}")
        result, ins, outs = measure(model, executables / solver, runtime, io.BytesIO(data))
        if result["executable_sha256"] != digest or (ins, outs) != (row["input_sha256"], row["stdout_sha256"]):
            raise ValueError(f"unexpected binary, input or output: {case}/{solver}")
        if solver == "residue":
            expected = 0
            if row["family"] == "fallback":
                target, size, *coins = map(int, data.split())
                if len(coins) != size or gcd(*coins) != 1 or len(set(coins)) != size or not all(0 < c <= target for c in coins):
                    raise ValueError("fallback counting control requires distinct non-normalized coins")
                expected = sum(target - coin + 1 for coin in coins)
            if result["fallback_visits"] != expected:
                raise ValueError(f"unexpected fallback iterations: {case}, expected {expected}, saw {result['fallback_visits']}")
        group = forecasts.setdefault(case, {})
        if solver in group:
            raise ValueError(f"duplicate solver/input: {case}/{solver}")
        group[solver] = result
    if len(forecasts) != 12 or any(set(group) != {"frontier", "residue", "bundles"} for group in forecasts.values()):
        raise ValueError("incomplete crossed panel")
    return forecasts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executables", required=True, type=Path, help="directory holding frontier, bundles and residue")
    parser.add_argument("--registered-files", required=True, type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    raw = (json.dumps(capture(args.executables, args.registered_files), sort_keys=True, indent=2) + "\n").encode()
    dest = HERE / "forecasts.json"
    if args.write:
        dest.write_bytes(raw)
    elif dest.read_bytes() != raw:
        parser.exit(1, "blind forecasts differ from the frozen file\n")
    print(f"{sha256(raw).hexdigest()}  forecasts.json")
