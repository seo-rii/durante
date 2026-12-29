"""Compute the position-weighted total of inspection codes for a list of record IDs.

Read n, order and seed as three ASCII whitespace-separated fields.
The numbers are unsigned decimal integers with 1 <= n <= 2**21 and
0 <= seed < 2**64. Start at state = seed. Each draw replaces state by
(6364136223846793005 * state + 1442695040888963407) modulo 2**64
and returns the top 32 bits of the new state.

Draw one unsigned 32-bit inspection code for each record ID in
0..n-1, in ascending order. Start with the same ascending list of
32-bit IDs. In linear order leave it unchanged. In shuffled order,
continue the draw sequence. For i from n-1 down to 1 swap list
positions i and floor(draw() * (i+1) / 2**32), using zero-based
positions. Both orders visit every ID exactly once.

Print the sum of (i+1) * code[id[i]] over positions i from 0 to n-1,
modulo 2**64. Every product is below 2**53. The sum can wrap.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("linear", "shuffled")
SEED = 0x6CE5F29405C8BA13
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "mapped")
COMMANDS = trial.solver_commands("stampmap", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "stampmap-inputs.json.gz"
ARCHIVE = model.HERE / "stampmap.json.gz"
REGISTRATION = "8a5e822d4eab12d353ed80d2d5d7a8cd6025841507acbcec40222a756c61d560"
PIN = None


def stream(n, order, state):
    def draw():
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return state >> 32

    codes = array("I", (draw() for _ in range(n)))
    ids = array("I", range(n))
    if order == "shuffled":
        for i in range(n - 1, 0, -1):
            j = (draw() * (i + 1)) >> 32
            ids[i], ids[j] = ids[j], ids[i]
    return codes, ids


def weighted(codes, ids):
    return sum(position * codes[record] for position, record in enumerate(ids, 1)) % 2**64


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid stamp map parameters")
    return weighted(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown stamp map sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("stampmap.cpp", "stampmap.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT)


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
