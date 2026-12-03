"""Fixed ordinary inputs for the uninstrumented native-clock comparison."""
from functools import cache
from hashlib import sha256

from experiments.frontier_short_clock.corpus import optimum

COIN_SOLVERS = ("frontier", "bundles", "residue")
COINS = (
    ("coin-dense", 184321, (1, 3, 19, 71, 223, 509)),
    ("coin-spaced", 589127, (11, 339, 980, 5221, 10691, 20947)),
    ("coin-fallback", 379011, (1, 6502, 6503)),
    ("coin-mixed", 963111, (1, 16, 61, 235, 1283, 3022, 10438)),
)
# The independent offline-RMQ and queue-relaxation oracles from the pinned
# aonohako corpus are run by build.py before compiling the two solvers per problem.
GENERATED = (
    ("rmq-narrow", "range_min", (34781, 140003, 3, 91, 205333), 5131888663),
    ("rmq-wide", "range_min", (94051, 400009, 181, 5021, 980427), 316846624),
    ("paths-medium", "shortest_paths", (17633, 75431, 19, 13387), 795655),
    ("paths-large", "shortest_paths", (34651, 231011, 53, 220873), 3045679),
)
SUBMISSIONS = {"range_min": ("rmq-tree", "rmq-table"), "shortest_paths": ("paths-heap", "paths-dial")}


def reference_stdout(iterations=16_000_000):
    """Compose affine transitions by exponentiation, independently of the sequential loop."""
    mask = (1 << 64) - 1
    multiplier, increment = 6364136223846793005, 1442695040888963407
    state = 37
    while iterations:
        if iterations & 1:
            state = (multiplier * state + increment) & mask
        increment = (increment * (1 + multiplier)) & mask
        multiplier = multiplier * multiplier & mask
        iterations >>= 1
    return f"{state}\n"


@cache
def cases():
    rows = []

    def add(name, problem, family, solvers, stdin, gold):
        stdout = f"{gold}\n"
        rec = dict(case=name, problem=problem, family=family, split="holdout", stdin=stdin,
                   expected_stdout=stdout, input_sha256=sha256(stdin.encode()).hexdigest(),
                   stdout_sha256=sha256(stdout.encode()).hexdigest())
        rows.extend(dict(rec, solver=solver) for solver in solvers)

    for name, target, coins in COINS:
        stdin = f"{target} {len(coins)}\n" + " ".join(map(str, coins)) + "\n"
        add(name, "3610093", name, COIN_SOLVERS, stdin, optimum(target, coins))
    for name, problem, params, gold in GENERATED:
        add(name, problem, name, SUBMISSIONS[problem], " ".join(map(str, params)) + "\n", gold)
    return rows
