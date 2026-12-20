"""Print the total of rectangle sums on a fixed square grid of bytes.

Read the query count, side length, central or global, and a uint64 seed.
Advance the 64-bit linear congruential generator below before each draw.
Fill the grid in row order from the high byte, then draw once per query.
Bits 28..31 and 22..27 plus one give height and width, capped at the side.
The two high 16-bit fields select the top row and left column by scaling
to the number of legal starts. Central queries fit in the middle 64 by 64
square. Both modes use the whole grid when the side is at most 64.

A grid prefix is below 2**28. Each query contributes at most 16 * 64 * 255,
so the total over at most 2**17 queries is below 2**35.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 131_072
SEED = 0x5BA46DA321FE70C9
MULTIPLIER = 2862933555777941757
INCREMENT = 3037000493
SIZES = (128, 256, 512, 1024)
ORDERS = ("central", "global")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("integral", "rows")
COMMANDS = trial.solver_commands("rectsum", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "rectsum-inputs.json.gz"
ARCHIVE = model.HERE / "rectsum.json.gz"
REGISTRATION = "1d7fc522ff4d9fdb8884d96ce72d1fc3d6af0d0bdbaa7ac7c7eb38075360d065"
PIN = None


def words(state):
    while True:
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        yield state


def rectangles(n, side, mode, stream):
    span = min(64, side) if mode == "central" else side
    offset = (side - span) // 2
    for _ in range(n):
        word = next(stream)
        height = min(side, 1 + ((word >> 28) & 15))
        width = min(side, 1 + ((word >> 22) & 63))
        top = offset + ((word >> 48) * (span - height + 1) >> 16)
        left = offset + (((word >> 32) & 65535) * (span - width + 1) >> 16)
        yield top, left, top + height, left + width


def solve(n, side, mode, seed):
    """Weight each cell by the number of rectangles covering it."""
    require(all(type(x) is int for x in (n, side, seed)) and 1 <= n <= N
            and 1 <= side <= SIZES[-1] and mode in ORDERS and 0 <= seed < 2**64,
            "invalid rectangle parameters")
    stream = words(seed)
    grid = bytes(next(stream) >> 56 for _ in range(side * side))
    stride = side + 1
    corners = array("i", [0]) * (stride * stride)
    for top, left, bottom, right in rectangles(n, side, mode, stream):
        corners[top * stride + left] += 1
        corners[top * stride + right] -= 1
        corners[bottom * stride + left] -= 1
        corners[bottom * stride + right] += 1
    total = 0
    counts = [0] * side
    for row in range(side):
        delta = 0
        for col in range(side):
            delta += corners[row * stride + col]
            counts[col] += delta
            total += counts[col] * grid[row * side + col]
    return total


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(side, mode):
    require(type(side) is int and (side, mode) in SAMPLES, "unknown rectangle sample")
    total = solve(N, side, mode, SEED)
    return f"{N} {side} {mode} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{side}/{mode}", *generate(side, mode)) for side, mode in SAMPLES)
    return trial.prepare(root, ("rectsum.cpp", "rectsum.rs"), COMMANDS, samples,
                         count=N, seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT)


def labels():
    for build, side, mode in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{side}/{mode}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
