"""Route values through two distinct permutations and sum their weighted positions.

Read n (2..2**20), a shuffle range (random or local) and an unsigned
64-bit seed. Shuffle 0..n-1 twice to obtain order and dest, continuing
the same generator stream. For random, shuffle the entire sequence.
For local, process successive chunks of up to 256 elements from left
to right. For each prefix length k from the chunk length down to 2,
advance the LCG modulo 2**64. Swap the last element of the prefix with
zero-based entry floor(k * (state >> 32) / 2**32) within the chunk.
If the permutations coincide, exchange the first two entries of dest.

For each zero-based i place value i+1 at position dest[order[i]].
Return the sum over positions p of (p+1) times the value placed there.
The maximum sum is 1**2 + ... + n**2, below 2**59.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 1_048_576
SIZES = (8192, 65536, 262144, N)
ORDERS = ("random", "local")
CHUNK = 256
SEED = 0x6D4AB67C9EF12D83
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("fused", "inverse")
COMMANDS = trial.solver_commands("rerouting", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "rerouting-inputs.json.gz"
ARCHIVE = model.HERE / "rerouting.json.gz"
REGISTRATION = "41bef9f95bee1e66de7df1fdeaa3b8eefddbb7769a275b2c8a9e6fba4a4885f8"
PIN = None


def permutations(n, mode, state):
    width = CHUNK if mode == "local" else n

    def shuffle():
        nonlocal state
        values = array("I", range(n))
        for start in range(0, n, width):
            for size in range(min(width, n - start), 1, -1):
                state = (state * MULTIPLIER + INCREMENT) % 2**64
                i = start + size - 1
                j = start + ((size * (state >> 32)) >> 32)
                values[i], values[j] = values[j], values[i]
        return values

    order, dest = shuffle(), shuffle()
    if order == dest:
        dest[0], dest[1] = dest[1], dest[0]
    return order, dest


def weighted_sum(order, dest):
    """Use the squared displacement identity without materializing the placed values."""
    n = len(order)
    # The source and destination positions have the same sum of squares.
    # Expanding (i - p)**2 gives twice the loss from the maximum sum.
    loss = sum((i - dest[key]) ** 2 for i, key in enumerate(order))
    return n * (n + 1) * (2 * n + 1) // 6 - loss // 2


def solve(n, mode, seed):
    require(type(n) is int and 2 <= n <= N and mode in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid rerouting parameters")
    return weighted_sum(*permutations(n, mode, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, mode):
    require(type(n) is int and (n, mode) in SAMPLES, "unknown rerouting sample")
    total = solve(n, mode, SEED)
    return f"{n} {mode} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("rerouting.cpp", "rerouting.rs"), COMMANDS, samples,
                         chunk=CHUNK, seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT)


def labels():
    for build, n, mode in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{mode}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
