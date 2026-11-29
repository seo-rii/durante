"""Four held-out minimum-coin inventories on the registered C++ solver binaries."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_shape_clock.corpus import bundle_iterations, minimum_coins

SOLVERS = ("bundles", "residue", "frontier")
# Both pairs admit a 3584/4093 decomposition without needing a unit coin.
SMALL_TARGET = 69 * 4093 + 19 * 3584
LARGE_TARGET = 233 * 4093 + 55 * 3584
INVENTORIES = {
    "stepped": (SMALL_TARGET, (19, 83, 517, 1163, 3584, 4093)),
    "upper-band": (SMALL_TARGET, (3584, 3659, 3743, 3847, 4001, 4093)),
    "mixed": (LARGE_TARGET, (37, 683, 1493, 3011, 3584, 4093)),
    # All but the largest coin are multiples of 512.
    "modular": (LARGE_TARGET, (1536, 2048, 2560, 3072, 3584, 4093)),
}


def cases():
    result = {}
    for shape, (target, coins) in INVENTORIES.items():
        stdin = f"{target} {len(coins)}\n" + " ".join(map(str, coins)) + "\n"
        result["coins-" + shape] = dict(
            family="coins", problem="3610093", shape=shape, stdin=stdin,
            expected_stdout=f"{minimum_coins(target, coins)}\n", solvers=list(SOLVERS),
            amount_iterations=bundle_iterations(target, coins),
        )
    return result


def export(directory):
    folder = directory / "inputs"
    folder.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, case in cases().items():
        data = case["stdin"].encode("ascii")
        (folder / name).write_bytes(data)
        for solver in SOLVERS:
            row = dict(case=name, solver=solver, shape=case["shape"], problem=case["problem"],
                       input_sha256=sha256(data).hexdigest(),
                       stdout_sha256=sha256(case["expected_stdout"].encode("ascii")).hexdigest())
            if solver == "bundles":
                row["amount_iterations"] = case["amount_iterations"]
            manifest.append(row)
    (directory / "corpus.json").write_text(json.dumps({"cases": manifest}, indent=2, sort_keys=True) + "\n",
                                          encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_directory", type=Path)
    export(parser.parse_args().output_directory)
