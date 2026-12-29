"""Find the longest run of visits to shelves with a nonzero product status.

Read n, order and seed as three ASCII whitespace-separated fields.
The numbers are unsigned decimal integers, 1 <= n <= 2**21 and
0 <= seed < 2**64. Start at state = seed. For each draw with bound b,
replace state by (6364136223846793005 * state + 1442695040888963407)
modulo 2**64 and return floor(b * (state >> 32) / 2**32).

For each of ceil(n/9) product classes draw a status byte with bound 8.
Then assign each shelf from 0 to n-1 a class drawn with the class count
as the bound. Begin with the shelf IDs in ascending order. In global
order shuffle the entire list. In local order shuffle consecutive
blocks of 320 shelves from left to right, truncating the last block.
For a block of length m, count i down from m-1 to 1 and swap its
positions i and draw(i+1), using zero-based positions within the block.

Visit the resulting permutation once. Print the longest uninterrupted
run of nonzero statuses, allowing runs to cross block boundaries.
If every visited shelf has status zero, print 0.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("global", "local")
SEED = 0x39E486FAD30C72B5
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
CLASS_DIVISOR = 9
STATUSES = 8
BLOCK = 320
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "mapped")
COMMANDS = trial.solver_commands("aislerun", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "aislerun-inputs.json.gz"
ARCHIVE = model.HERE / "aislerun.json.gz"
REGISTRATION = "7b2829b2f5ec3195c2fc21f797d8b37f0a09e913f3c41210faa4f8dfd7447d37"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return ((state >> 32) * bound) >> 32

    count = (n + CLASS_DIVISOR - 1) // CLASS_DIVISOR
    statuses = array("B", (draw(STATUSES) for _ in range(count)))
    classes = array("I", (draw(count) for _ in range(n)))
    visits = array("I", range(n))
    width = BLOCK if order == "local" else n
    for first in range(0, n, width):
        for i in range(min(first + width, n) - 1, first, -1):
            j = first + draw(i - first + 1)
            visits[i], visits[j] = visits[j], visits[i]
    return statuses, classes, visits


def longest(statuses, classes, visits):
    """Each zero ends the current interval. The final interval may reach the end."""
    start = best = 0
    for i, shelf in enumerate(visits):
        if not statuses[classes[shelf]]:
            best = max(best, i - start)
            start = i + 1
    return max(best, len(visits) - start)


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid aisle run parameters")
    return longest(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown aisle run sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("aislerun.cpp", "aislerun.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         class_divisor=CLASS_DIVISOR, statuses=STATUSES, block=BLOCK)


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
