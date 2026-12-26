"""Find the shortest nonempty contiguous segment with sum at least 7*n+1.

Read three ASCII whitespace-separated fields n, order and seed. The
numbers are unsigned decimal integers with 1 <= n <= 524288 and
0 <= seed < 2**64. Starting from the seed, multiply by 6364136223846793005
and add 1442695040888963407 modulo 2**64 before each value.
For random, take the top ten bits plus one. For bursts, take the top
three bits plus one except at positions 64, 128, ... (one-based),
where the value is 1024 plus the top ten bits.
Print the minimum length or zero if the entire array falls short.
"""
from array import array
from functools import lru_cache
from itertools import accumulate, product

from . import default_model as model, walk_measure as trial
from collect import require


SIZES = (4096, 32768, 131072, 524288)
ORDERS = ("random", "bursts")
SEED = 0x91E5483A1B6F70CD
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
PERIOD = 64
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("window", "prefix")
COMMANDS = trial.solver_commands("shortspan", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "shortspan-inputs.json.gz"
ARCHIVE = model.HERE / "shortspan.json.gz"
REGISTRATION = "8ffd265b75ab2dfe2777c076d787e1c1a05e161d4eb3e75045728869b93b5bee"
PIN = None


def values(n, order, state):
    numbers = array("I")
    for pos in range(1, n + 1):
        state = (state * MULTIPLIER + INCREMENT) % 2**64
        if order == "random":
            value = 1 + (state >> 54)
        elif pos % PERIOD == 0:
            value = 1024 + (state >> 54)
        else:
            value = 1 + (state >> 61)
        numbers.append(value)
    return numbers


def shortest(numbers):
    """Search lengths. A qualifying segment can always be extended by positive values."""
    n = len(numbers)
    target = 7 * n + 1
    sums = list(accumulate(numbers, initial=0))
    if sums[-1] < target:
        return 0
    lo, hi = 1, n
    while lo < hi:
        width = (lo + hi) // 2
        if any(sums[i] - sums[i - width] >= target for i in range(width, n + 1)):
            hi = width
        else:
            lo = width + 1
    return lo


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= SIZES[-1] and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid short span parameters")
    return shortest(values(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown short span sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("shortspan.cpp", "shortspan.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT, period=PERIOD)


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
