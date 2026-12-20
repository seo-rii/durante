"""Accumulate rainfall between consecutive observations of each station.

Read an event count, a station count, cyclic or random, and an unsigned
64-bit seed. At times 1 through n advance the seed by the LCG below
modulo 2**64. Cycle through stations starting at zero, or multiply
the high 32 bits by the station count and take the high 32 bits of
that product. Bits 12 through 31 give the new intensity. Each reading
lasts only until the next observation of that station.

Every interval is shorter than n and every intensity is below 2**20.
With at most n intervals and n < 2**21, the total is below 2**62.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 1_572_864
SIZES = (512, 16384, 262144, 1048576)
ORDERS = ("cyclic", "random")
SEED = 0x6E624EB70DAFD37D
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("packed", "split")
COMMANDS = trial.solver_commands("rainfall", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "rainfall-inputs.json.gz"
ARCHIVE = model.HERE / "rainfall.json.gz"
REGISTRATION = "794b24d9d3e5c43152be3836d8a0fd20e00c411aa19bafac4d49dc2ab218796f"
PIN = None


def solve(n, stations, order, seed):
    """Look forward from each reading by visiting the generated words in reverse."""
    require(all(type(x) is int for x in (n, stations, seed)) and 1 <= n <= N
            and 1 <= stations <= SIZES[-1] and order in ORDERS and 0 <= seed < 2**64,
            "invalid rainfall parameters")
    words = array("Q")
    for _ in range(n):
        seed = (MULTIPLIER * seed + INCREMENT) & 0xffffffffffffffff
        words.append(seed)
    following = array("I", [0]) * stations
    total = 0
    for i in range(n, 0, -1):
        word = words[i - 1]
        station = (i - 1) % stations if order == "cyclic" else ((word >> 32) * stations) >> 32
        if following[station]:
            total += (following[station] - i) * ((word >> 12) & 0xfffff)
        following[station] = i
    return total


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(stations, order):
    require(type(stations) is int and (stations, order) in SAMPLES, "unknown rainfall sample")
    total = solve(N, stations, order, SEED)
    return f"{N} {stations} {order} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{s}/{o}", *generate(s, o)) for s, o in SAMPLES)
    return trial.prepare(root, ("rainfall.cpp", "rainfall.rs"), COMMANDS, samples,
                         count=N, seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT)


def labels():
    for build, stations, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{stations}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
