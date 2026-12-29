"""Find the peak number of waiting jobs after n service intervals.

Read n, order and seed as three ASCII whitespace-separated fields.
The numbers are unsigned decimal integers, 1 <= n <= 2**21 and
0 <= seed < 2**64. Start at state = seed. For each draw with bound b,
replace state by (6364136223846793005 * state + 1442695040888963407)
modulo 2**64 and return floor(b * (state >> 32) / 2**32).

Group consecutive intervals into blocks of 64 in burst order or one
in mixed order. Truncate the last block. At the start of each block
draw a bit with bound 2. For each interval draw arrivals and service
capacity in that order, both with bound 32. If the bit is 1 add 32
to arrivals, otherwise add 32 to capacity. Record arrivals minus
capacity as a signed 32-bit change.

Start with an empty queue. Apply each change in order, setting the
queue length to zero whenever it would go negative. Unused capacity
expires at the end of the interval. Print the maximum queue length
after service, including the initial zero.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("burst", "mixed")
SEED = 0x672BC5A91E438DF7
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
BLOCK = 64
BOUND = 32
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "prefix")
COMMANDS = trial.solver_commands("queuepeak", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "queuepeak-inputs.json.gz"
ARCHIVE = model.HERE / "queuepeak.json.gz"
REGISTRATION = "6695deb376c33cd4337fd0ff9ce6da8e66f9cb757d24eff796b42ed037ed4e0c"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return ((state >> 32) * bound) >> 32

    changes = array("i")
    width = BLOCK if order == "burst" else 1
    for first in range(0, n, width):
        bias = BOUND if draw(2) else -BOUND
        for _ in range(min(width, n - first)):
            changes.append(draw(BOUND) - draw(BOUND) + bias)
    return changes


def peak(changes):
    waiting = best = 0
    for change in changes:
        waiting = max(0, waiting + change)
        best = max(best, waiting)
    return best


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid queue peak parameters")
    return peak(stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown queue peak sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("queuepeak.cpp", "queuepeak.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT, block=BLOCK, bound=BOUND)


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
