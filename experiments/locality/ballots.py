"""Sum the absolute winning margin in the district updated by each report.

Read a report count, power-of-two district count, order (sequential or
scattered) and unsigned 64-bit seed. All totals start at zero. Advance
the LCG once per report modulo 2**64. The zero-based report number or
the high 20 bits select a district modulo the district count. Bits
36..40 and 28..32 add 0..31 votes to its first and second candidates.
Count the margin after both additions, even if neither received a vote.

Each total and absolute margin stays below 2**25. The answer is at
most 31n(n+1)/2 < 2**44 for n up to 2**20.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 1_048_576
SIZES = (512, 8192, 131072, 1048576)
ORDERS = ("sequential", "scattered")
SEED = 0x983A24C59D7F61B3
MULTIPLIER = 2862933555777941757
INCREMENT = 3037000493
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("counts", "margin")
COMMANDS = trial.solver_commands("ballots", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "ballots-inputs.json.gz"
ARCHIVE = model.HERE / "ballots.json.gz"
REGISTRATION = "9fefb596f1a7bab2d39b976684db1c54d6232a43f25f91a8d38499962aaab7c0"
PIN = None


def reports(n, districts, order, state):
    for i in range(n):
        state = (state * MULTIPLIER + INCREMENT) % 2**64
        index = i if order == "sequential" else state >> 44
        yield index % districts, (state >> 36) & 31, (state >> 28) & 31


def unmatched(districts, events):
    """Cancel opposing votes in pairs. Only one side can carry votes forward."""
    second = bytearray(districts)
    remaining = array("I", [0]) * districts
    total = 0
    for district, a, b in events:
        if second[district]:
            b += remaining[district]
        else:
            a += remaining[district]
        second[district] = b > a
        remaining[district] = a + b - 2 * min(a, b)
        total += remaining[district]
    return total


def solve(n, districts, order, seed):
    require(all(type(x) is int for x in (n, districts, seed)) and 1 <= n <= N
            and 1 <= districts <= SIZES[-1] and districts.bit_count() == 1
            and order in ORDERS and 0 <= seed < 2**64, "invalid ballot parameters")
    return unmatched(districts, reports(n, districts, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(districts, order):
    require(type(districts) is int and (districts, order) in SAMPLES, "unknown ballot sample")
    total = solve(N, districts, order, SEED)
    return f"{N} {districts} {order} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{d}/{o}", *generate(d, o)) for d, o in SAMPLES)
    return trial.prepare(root, ("ballots.cpp", "ballots.rs"), COMMANDS, samples,
                         count=N, seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT)


def labels():
    for build, districts, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{districts}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
