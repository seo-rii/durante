"""Sum the distances between surviving neighbors as points leave a line.

Read n (1..2**20), an order (random or local) and an unsigned 64-bit seed.
Start with the permutation 1..n. Shuffle it as a whole in random order.
In local order shuffle consecutive chunks of at most 256 entries from
left to right, keeping the same generator state across chunks. For each
remaining prefix of length k, from the chunk length down to 2, advance
the LCG modulo 2**64. Swap the final entry of the prefix with zero-based
entry floor(k * (state >> 32) / 2**32) within the chunk.

Remove the points in this order. For each point add right - left for
its closest remaining neighbors, using permanent sentinels at 0 and n+1.
At removal i (one-based) the distance is at most i+1, so the sum is
at most n*(n+3)/2 and fits in 64 bits.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 1_048_576
SIZES = (4096, 65536, 262144, N)
ORDERS = ("random", "local")
CHUNK = 256
SEED = 0x9E1D6248AF73CB05
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("records", "columns")
COMMANDS = trial.solver_commands("unlinking", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "unlinking-inputs.json.gz"
ARCHIVE = model.HERE / "unlinking.json.gz"
REGISTRATION = "5582c7c49d6e865bede2237539ecccdf68f3f5f25a4ee3b4eae78d88f79cec14"
PIN = None


def permutation(n, order, state):
    points = array("I", range(1, n + 1))
    width = CHUNK if order == "local" else n
    for start in range(0, n, width):
        for size in range(min(width, n - start), 1, -1):
            state = (state * MULTIPLIER + INCREMENT) % 2**64
            i = start + size - 1
            j = start + ((size * (state >> 32)) >> 32)
            points[i], points[j] = points[j], points[i]
    return points


def distance_sum(points):
    """A neighbor survives if its removal rank exceeds the current rank."""
    n = len(points)
    rank = array("I", [n + 1]) * (n + 2)
    for time, point in enumerate(points, 1):
        rank[point] = time
    stack = [0]
    total = 0
    for right in range(1, n + 2):
        # Ranks decrease down the line of pending points. When a point
        # leaves the stack, its right neighbor has arrived and its left
        # neighbor is now on top. The right sentinel closes every gap.
        while rank[stack[-1]] < rank[right]:
            stack.pop()
            total += right - stack[-1]
        stack.append(right)
    return total


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid unlinking parameters")
    return distance_sum(permutation(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown unlinking sample")
    total = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("unlinking.cpp", "unlinking.rs"), COMMANDS, samples,
                         chunk=CHUNK, seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT)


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
