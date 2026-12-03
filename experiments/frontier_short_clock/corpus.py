"""Produce crossed minimum-coin inputs for an unchanged breadth-first solver."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

# Multiplying every denomination and the target by the same factor preserves
# all queue choices and the optimal answer. The visited array still grows.
BASE_TARGET = 262_139
HELD_OUT = {
    "direct": (BASE_TARGET, 4_093, 8_129, 16_381, 65_521, 131_071),
    "sparse": (1_024, 2_048, 4_096, 8_192, 16_384, 16_379),
    "mixed": (15, 136, 1_024, 2_051, 8_192, 16_379),
    "dense": (1, 7, 31, 67, 127, 251),
}
SCALES = (1, 8, 32)
ANCHORS = (
    ("tiny-direct", 23, (23, 2, 3, 5, 7, 11), 1),
    ("large-direct", 29, (2, 5, 7, 13, 19, 29), 327_680),
    ("small-dense", 131_071, (1, 5, 17, 41, 101, 257), 1),
    ("medium-sparse", 11 * 8_192 + 13 * 1_019, (128, 512, 1_019, 1_024, 2_048, 8_192), 11),
)


@lru_cache(maxsize=None)
def optimum(target, coins):
    # Ascending complete knapsack on the unscaled amounts is independent of BFS.
    sentinel = target + 1
    best = [0] + [sentinel] * target
    for coin in coins:
        for amount in range(coin, target + 1):
            step = best[amount - coin] + 1
            if step < best[amount]:
                best[amount] = step
    return -1 if best[target] == sentinel else best[target]


def make_case(name, split, family, base_target, denominations, scale):
    target = scale * base_target
    coins = [scale * coin for coin in denominations]
    stdin = f"{target} {len(coins)}\n" + " ".join(map(str, coins)) + "\n"
    expected = f"{optimum(base_target, denominations)}\n"
    return dict(case=name, split=split, target=target, scale=scale, family=family, stdin=stdin,
                expected_stdout=expected, input_sha256=sha256(stdin.encode()).hexdigest(),
                stdout_sha256=sha256(expected.encode()).hexdigest())


def cases():
    anchors = [make_case(f"anchor-{name}", "calibration", name, target, coins, scale)
               for name, target, coins, scale in ANCHORS]
    held_out = [make_case(f"frontier-{family}-x{scale}", "holdout", family, BASE_TARGET, coins, scale)
                for family, coins in HELD_OUT.items() for scale in SCALES]
    return anchors + held_out


def write_cases(directory, panel):
    inputs = directory / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    rows = []
    for case in panel:
        row = case.copy()
        (inputs / row["case"]).write_bytes(row.pop("stdin").encode())
        row.pop("expected_stdout")
        rows.append(dict(row, solver="frontier", problem="3610093"))
    (directory / "corpus.json").write_text(json.dumps({"cases": rows}, indent=2, sort_keys=True) + "\n", encoding="ascii")


def export(directory):
    write_cases(directory, cases())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    export(cli.parse_args().directory)
