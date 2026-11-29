"""Regenerate registered coin inputs and add a matched six-input loop-frequency panel."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_coin_transfer import corpus as transfer
from experiments.contest_shape_clock import corpus as shapes
from experiments.contest_size_clock import corpus as sizes

SOLVERS = transfer.SOLVERS
PROBLEM = "3610093"

# Each target has a feasible witness using the two shared denominations.
# All three inventories at a given target also have equal cardinality and maximum.
TARGETS = {"small": 79 * 2053 + 31 * 1799, "large": 163 * 5003 + 41 * 4608}
INVENTORIES = {
    "small": {
        "dense": (7, 127, 521, 1291, 1799, 2053),
        "modular": (257, 514, 1028, 1542, 1799, 2053),
        "cluster": (1799, 1847, 1933, 1999, 2029, 2053),
    },
    "large": {
        "dense": (43, 197, 911, 3221, 4608, 5003),
        "modular": (768, 1536, 2304, 3840, 4608, 5003),
        "cluster": (4608, 4691, 4777, 4861, 4973, 5003),
    },
}


def registered_coin_inputs():
    for scale, size in (("small", 449), ("medium", 2437), ("large", 12011)):
        stdin, answer = sizes.coins_input(size)
        yield "coins-" + scale, scale, stdin, answer, SOLVERS[:2]
    for family, shape, stdin in shapes.inputs():
        if family == "coins":
            target, _, *coins = map(int, stdin.split())
            yield "coins-" + shape, shape, stdin, shapes.minimum_coins(target, coins), SOLVERS[:2]
    for name, case in transfer.cases().items():
        yield name, case["shape"], case["stdin"], int(case["expected_stdout"]), SOLVERS


def cases():
    panel = {}
    for name, shape, stdin, answer, solvers in registered_coin_inputs():
        panel[name] = dict(split="history", shape=shape, stdin=stdin, expected_stdout=f"{answer}\n",
                           solvers=solvers)
    for size, inventories in INVENTORIES.items():
        target = TARGETS[size]
        for shape, coins in inventories.items():
            stdin = f"{target} {len(coins)}\n" + " ".join(map(str, coins)) + "\n"
            answer = shapes.minimum_coins(target, coins)
            panel[f"loop-{size}-{shape}"] = dict(split="fresh", shape=shape, stdin=stdin,
                                                 expected_stdout=f"{answer}\n", solvers=SOLVERS)
    return panel


def export(directory):
    inputs = directory / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    expected = {}
    for study in ("contest_size_clock", "contest_shape_clock", "contest_coin_transfer"):
        old = json.loads((HERE.parent / study / "registration.json").read_bytes())
        expected.update({(row["case"], row["solver"]): (row["input_sha256"], row["stdout_sha256"])
                         for row in old["cases"] if row["problem"] == PROBLEM})
    manifest = []
    for name, case in cases().items():
        stdin = case["stdin"].encode("ascii")
        hashes = sha256(stdin).hexdigest(), sha256(case["expected_stdout"].encode("ascii")).hexdigest()
        (inputs / name).write_bytes(stdin)
        for solver in case["solvers"]:
            if case["split"] == "history" and expected.pop((name, solver)) != hashes:
                raise ValueError(f"changed registered input or oracle for {name}/{solver}")
            row = dict(case=name, solver=solver, split=case["split"], shape=case["shape"], problem=PROBLEM,
                       input_sha256=hashes[0], stdout_sha256=hashes[1])
            if solver == "bundles":
                target, _, *coins = map(int, stdin.split())
                row["amount_iterations"] = shapes.bundle_iterations(target, coins)
            manifest.append(row)
    if expected:
        raise ValueError(f"missing history cells: {sorted(expected)}")
    (directory / "corpus.json").write_text(json.dumps({"cases": manifest}, indent=2, sort_keys=True) + "\n",
                                          encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    export(parser.parse_args().directory)
