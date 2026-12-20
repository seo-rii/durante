"""Count distinct positive subset sums no greater than a limit.

Read an item count, inclusive limit, distribution (dense or sparse) and
unsigned 64-bit seed. Advance the LCG modulo 2**64 before each item.
Dense weights are one plus the top 11 bits. Sparse weights are 64 times
one plus the top 5 bits. Each item can be used at most once, including
when other items have the same weight.
"""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 256
SIZES = (1023, 8191, 32767, 131071)
ORDERS = ("dense", "sparse")
SEED = 0x4CAD88E3F590271D
MULTIPLIER = 6364136223846793005
INCREMENT = 1
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("bytes", "packed")
COMMANDS = trial.solver_commands("subsetweights", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "subsetweights-inputs.json.gz"
ARCHIVE = model.HERE / "subsetweights.json.gz"
REGISTRATION = "9afc086a5b7f50768c424a7c20b91a19de3bf5c885f4fea753aac506e2d812df"
PIN = None


def weights(n, order, state):
    for _ in range(n):
        state = (state * MULTIPLIER + INCREMENT) % 2**64
        yield (state >> 53) + 1 if order == "dense" else ((state >> 59) + 1) * 64


def solve(n, limit, order, seed):
    require(all(type(x) is int for x in (n, limit, seed)) and 1 <= n <= N
            and 1 <= limit <= SIZES[-1] and order in ORDERS and 0 <= seed < 2**64,
            "invalid subset weight parameters")
    # An arbitrary-precision integer holds the reachable sums, including zero.
    mask = (1 << (limit + 1)) - 1
    reachable = 1
    for weight in weights(n, order, seed):
        reachable |= (reachable << weight) & mask
    return reachable.bit_count() - 1


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(limit, order):
    require(type(limit) is int and (limit, order) in SAMPLES, "unknown subset weight sample")
    answer = solve(N, limit, order, SEED)
    return f"{N} {limit} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{limit}/{order}", *generate(limit, order)) for limit, order in SAMPLES)
    return trial.prepare(root, ("subsetweights.cpp", "subsetweights.rs"), COMMANDS, samples,
                         count=N, seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT)


def labels():
    for build, limit, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{limit}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
