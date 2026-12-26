"""Find the largest sum of a nonempty contiguous slice of a generated array.

Read exactly three ASCII whitespace-separated fields n, order and seed.
The numbers are unsigned decimal integers, 1 <= n <= 4194304 and
0 <= seed < 2**64. Start with the seed and multiply by 6364136223846793005
modulo 2**64 before each element. Its magnitude is 2**30 minus the
unsigned value of bits 33..62, with bit zero least significant.

For mixed, the high bit of each state selects the sign (one means
negative). For runs, reuse the sign of the first element in each block
of 64, including the last partial block. Magnitudes are unchanged.
Every sum fits in a signed 64-bit integer since n * 2**30 <= 2**52.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SIZES = (16384, 131072, 1048576, 4194304)
ORDERS = ("mixed", "runs")
SEED = 0xD1B54A32D192ED03
MULTIPLIER = 6364136223846793005
RUN = 64
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("kadane", "prefix")
COMMANDS = trial.solver_commands("bestsum", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "bestsum-inputs.json.gz"
ARCHIVE = model.HERE / "bestsum.json.gz"
REGISTRATION = "54876bb5c672d4cf68991f4528db4f6dc1563c577a711d02ff987c4beeb8996e"
PIN = None


def values(n, order, state):
    numbers = array("i")
    for i in range(n):
        state = state * MULTIPLIER & 0xffffffffffffffff
        if order == "mixed" or i % RUN == 0:
            negative = state >= 2**63
        magnitude = 2**30 - ((state >> 33) & (2**30 - 1))
        numbers.append(-magnitude if negative else magnitude)
    return numbers


def best_sum(numbers):
    require(len(numbers) > 0, "expected a nonempty sequence")
    best = numbers[0]
    running = 0
    for value in numbers:
        if running < 0:
            running = 0
        running += value
        if running > best:
            best = running
    return best


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= SIZES[-1] and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid maximum sum parameters")
    return best_sum(values(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown maximum sum sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("bestsum.cpp", "bestsum.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, run=RUN)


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
