"""Twelve held-out solvable inventories that must enter the amount-DP fallback."""
from functools import cache
from hashlib import sha256
import json
from math import gcd
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.frontier_short_clock.corpus import optimum

SIZES = ((2609, 35), (6521, 57), (17417, 79))


def inventories(largest):
    return {
        "three": (1, largest - 1, largest),
        "sparse": (113, 179, 397, largest - 1, largest),
        "many-small": (2, 3, 5, 7, 11, 23, 47, 97, 193, largest - 1, largest),
        "near-largest": (79, 157, largest - 7, largest - 3, largest - 1, largest),
    }


@cache
def cases():
    rows = []
    for scale, (largest, quotient) in enumerate(SIZES, 1):
        deficit = largest // 3 + 13
        target = (quotient + 1) * largest - deficit
        for family, coins in inventories(largest).items():
            # The minimum deficit is reachable with (largest - 1) coins and
            # is strictly smaller than the deficit of any small denomination.
            eligible = [c for c in coins if 0 < largest - c <= deficit]
            max_step = largest - min(eligible)
            min_steps = (deficit + max_step - 1) // max_step
            if gcd(*coins) != 1 or min_steps * min(eligible) <= target:
                raise ValueError("minimum-deficit representatives must exceed the target")
            answer = optimum(target, coins)
            if answer <= 0:
                raise ValueError("expected a solvable nontrivial input")
            stdin = f"{target} {len(coins)}\n" + " ".join(map(str, coins)) + "\n"
            expected = f"{answer}\n"
            rows.append(dict(case=f"dp-{family}-{scale}", solver="residue", problem="3610093",
                             family=family, scale=scale, split="holdout", target=target,
                             expected_iterations=sum(target - c + 1 for c in coins),
                             stdin=stdin, expected_stdout=expected, input_sha256=sha256(stdin.encode()).hexdigest(),
                             stdout_sha256=sha256(expected.encode()).hexdigest()))
    return rows


def export(directory):
    inputs = directory / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    metadata = []
    for row in cases():
        (inputs / row["case"]).write_bytes(row["stdin"].encode())
        metadata.append({k: v for k, v in row.items() if k not in ("stdin", "expected_stdout")})
    (directory / "corpus.json").write_text(json.dumps(dict(cases=metadata), sort_keys=True, indent=2) + "\n")
