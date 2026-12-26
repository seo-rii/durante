"""Count all nonempty square submatrices consisting entirely of ones.

Read exactly three ASCII whitespace-separated fields n, order and seed.
The two numbers are unsigned decimal integers, 1 <= n <= 4096 and
0 <= seed < 2**64. In row-major order, generate one bit per cell for
bits or one bit per horizontal block of 32 cells for runs. Start a
new block at each row boundary, truncating the last block if necessary.

Start with the seed and update the 64-bit state before each bit using
x ^= x << 13, x ^= x >> 7, x ^= x << 17 in sequence, dropping overflow
after each step. Write one when the high bit is clear. A zero seed
produces an all-one grid with n(n+1)(2n+1)/6 squares.
"""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


MAX_N = 4096
SIZES = (128, 512, 1024, 2048)
ORDERS = ("bits", "runs")
SEED = 0xA73F50CB629418ED
RUN = 32
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("rolling", "table")
COMMANDS = trial.solver_commands("solidtiles", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "solidtiles-inputs.json.gz"
ARCHIVE = model.HERE / "solidtiles.json.gz"
REGISTRATION = "0f5c456ff026f9aab95388893dfe040a56a3cfdc88084512d5611988e3c4bfbf"
PIN = None


def rows(n, order, state):
    width = RUN if order == "runs" else 1
    block = (1 << width) - 1
    mask = (1 << n) - 1
    for _ in range(n):
        bits = 0
        for start in range(0, n, width):
            state ^= state << 13 & 0xffffffffffffffff
            state ^= state >> 7
            state ^= state << 17 & 0xffffffffffffffff
            if state < 2**63:
                bits |= block << start
        yield bits & mask


def squares(grid):
    """A side k+1 square needs all four overlapping side k squares."""
    layer = list(grid)
    total = 0
    while any(layer):
        total += sum(row.bit_count() for row in layer)
        overlap = (a & b for a, b in pairwise(layer))
        layer = [row & (row >> 1) for row in overlap]
    return total


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= MAX_N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid solid tile parameters")
    return squares(rows(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown solid tile sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("solidtiles.cpp", "solidtiles.rs"), COMMANDS, samples,
                         seed=SEED, run=RUN)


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
