"""Sum changes between consecutive return intervals for each object.

Read a visit count n (1..2**20), a power-of-two object count (64..2**19),
an order (uniform or hot) and an unsigned 64-bit seed. Advance the LCG
once per visit modulo 2**64. Bits 42..60 select a zero-based object
modulo the count. In hot order, when any of the top three bits is set,
select within the first 1/64 of the objects instead.

Visits are numbered 1 through n. For each object, every three consecutive
visit times a, b, c contribute abs((c-b) - (b-a)). Overlapping triples
count separately. Each contribution is below n and the sum is below 2**40.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 1_048_576
SIZES = (512, 8192, 131072, 524288)
ORDERS = ("uniform", "hot")
SEED = 0xAB35D4EA1F7396C1
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("records", "columns")
COMMANDS = trial.solver_commands("recency", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "recency-inputs.json.gz"
ARCHIVE = model.HERE / "recency.json.gz"
REGISTRATION = "e4e5ab2147c09dc006cfec33cbbedbd5b6e40551510930a6d3facbee1aa261a1"
PIN = None


def visits(n, objects, order, state):
    for _ in range(n):
        state = (state * MULTIPLIER + INCREMENT) % 2**64
        limit = objects // 64 if order == "hot" and state >= 2**61 else objects
        yield (state >> 42) % limit


def changes(objects, events):
    """Remember the previous interval and the time it ended."""
    last = array("I", [0]) * objects
    interval = array("I", [0]) * objects
    total = 0
    for time, key in enumerate(events, 1):
        if last[key]:
            gap = time - last[key]
            if interval[key]:
                total += abs(gap - interval[key])
            interval[key] = gap
        last[key] = time
    return total


def solve(n, objects, order, seed):
    require(all(type(x) is int for x in (n, objects, seed)) and 1 <= n <= N
            and 64 <= objects <= SIZES[-1] and objects.bit_count() == 1
            and order in ORDERS and 0 <= seed < 2**64, "invalid recency parameters")
    return changes(objects, visits(n, objects, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(objects, order):
    require(type(objects) is int and (objects, order) in SAMPLES, "unknown recency sample")
    total = solve(N, objects, order, SEED)
    return f"{N} {objects} {order} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{k}/{o}", *generate(k, o)) for k, o in SAMPLES)
    return trial.prepare(root, ("recency.cpp", "recency.rs"), COMMANDS, samples,
                         count=N, seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT)


def labels():
    for build, objects, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{objects}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
