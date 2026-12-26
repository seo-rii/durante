"""Sum the one-based numbers of successful identity membership queries.

Read three ASCII whitespace-separated fields n, order and seed. The
numbers are unsigned decimal integers, 1 <= n <= 2**21 and 0 <= seed < 2**64.
Before each draw replace the state by 6364136223846793005 times the
state plus 1442695040888963407 modulo 2**64, starting at the seed.
For bound b return floor(b * (state >> 32) / 2**32).

First draw an identity for each key 0..n-1 with bound max(1, n//4).
Then draw n request keys with replacement in batches of 4096, including
a final partial batch. For a batch covering zero-based indices [a,b),
uniform requests draw with bound n and local requests add a to a draw
with bound b-a.

Finally generate 64 queries per batch in order. Each query draws an
identity with the original identity bound and a start s with bound b.
It succeeds if any request in [s,b) has that identity. Query numbers
do not restart at batch boundaries. There are at most 32768 queries.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("uniform", "local")
SEED = 0xA34FC7602D8195EB
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
ID_DIVISOR = 4
BATCH = 4096
QUERIES = 64
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "mapped")
COMMANDS = trial.solver_commands("recentids", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "recentids-inputs.json.gz"
ARCHIVE = model.HERE / "recentids.json.gz"
REGISTRATION = "c24268824af723e214bcad961bfaf33f3eae95c695a416a3e32f1e2d4dd4e804"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return (bound * (state >> 32)) >> 32

    count = max(1, n // ID_DIVISOR)
    ids = array("I", (draw(count) for _ in range(n)))
    requests = array("I")
    for begin in range(0, n, BATCH):
        width = min(BATCH, n - begin)
        offset, bound = (begin, width) if order == "local" else (0, n)
        requests.extend(offset + draw(bound) for _ in range(width))
    queries = []
    for begin in range(0, n, BATCH):
        end = min(begin + BATCH, n)
        for _ in range(QUERIES):
            queries.append((end, draw(count), draw(end)))
    return ids, requests, queries


def weighted_matches(ids, requests, queries):
    """Scan backwards. The first encounter decides all pending queries for that ID."""
    pending = {}
    total = 0
    q = len(queries)
    for i in range(len(requests) - 1, -1, -1):
        while q and queries[q - 1][0] == i + 1:
            _, target, start = queries[q - 1]
            pending.setdefault(target, []).append((q, start))
            q -= 1
        for number, start in pending.pop(ids[requests[i]], ()):
            if i >= start:
                total += number
    return total


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid recent identity parameters")
    return weighted_matches(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown recent identity sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("recentids.cpp", "recentids.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         id_divisor=ID_DIVISOR, batch=BATCH, queries=QUERIES)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
