"""Sum the one-based probe numbers whose categories appear in the same batch of events.

Read n, order and seed separated by ASCII whitespace. The numbers
are unsigned decimal integers with 1 <= n <= 2**21 and 0 <= seed < 2**64.
Start with state = seed. Before each draw, multiply the state by
6364136223846793005 and add 1442695040888963407 modulo 2**64.
A draw with bound b is floor(b * (state >> 32) / 2**32).

Draw a category for each key 0..n-1 with bound max(1, n//3).
Draw n event keys with replacement, in batches of up to 8192.
For a batch covering zero-based positions [a,b), uniform order
uses bound n and block order adds a to a draw with bound b-a.

After all events, draw 256 probes per batch in order, each with
the original category bound. Count each probe at most once even
if several events match. Number the probes across all batches.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("uniform", "block")
SEED = 0xB651DC370197CE45
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
CATEGORY_DIVISOR = 3
BATCH = 8192
PROBES = 256
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "mapped")
COMMANDS = trial.solver_commands("batchjoin", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "batchjoin-inputs.json.gz"
ARCHIVE = model.HERE / "batchjoin.json.gz"
REGISTRATION = "02dedd66ee0c229b73adb20717fb9a585a62aa5ee84d30c4d1886de7364412dc"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return (bound * (state >> 32)) >> 32

    count = max(1, n // CATEGORY_DIVISOR)
    categories = array("I", (draw(count) for _ in range(n)))
    keys = array("I")
    starts = range(0, n, BATCH)
    for begin in starts:
        width = min(BATCH, n - begin)
        offset, bound = (begin, width) if order == "block" else (0, n)
        keys.extend(offset + draw(bound) for _ in range(width))
    probes = [[draw(count) for _ in range(PROBES)] for _ in starts]
    return categories, keys, probes


def weighted_matches(categories, keys, probes):
    """Build a fresh set for each batch so previous events cannot qualify a probe."""
    total = 0
    serial = 0
    for begin, batch in zip(range(0, len(keys), BATCH), probes, strict=True):
        present = {categories[key] for key in keys[begin:begin + BATCH]}
        for target in batch:
            serial += 1
            if target in present:
                total += serial
    return total


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid batch join parameters")
    return weighted_matches(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown batch join sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("batchjoin.cpp", "batchjoin.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         category_divisor=CATEGORY_DIVISOR, batch=BATCH, probes=PROBES)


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
