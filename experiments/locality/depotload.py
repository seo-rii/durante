"""Find the busiest depot by the total weight of its deliveries.

Read n, order and seed as three ASCII whitespace-separated fields.
The numbers are unsigned decimal integers with 1 <= n <= 2**21 and
0 <= seed < 2**64. Starting at seed, each draw with bound b replaces
the state by (6364136223846793005 * state + 1442695040888963407)
modulo 2**64 and returns floor(b * (state >> 32) / 2**32).

There are d = max(1, n//6) depots. Assign each site from 0 through
n-1 to a depot with a draw bounded by d. Then draw n delivery sites
with replacement. Delivery i (zero based) weighs 1 + i % 16. In global
order use the range [0, n). In local order use the aligned block of
4096 sites containing i, truncating the last block at n. For every
third delivery (i = 2, 5, 8, ...) use only the first max(1, length//16)
sites of that range. Add the range start to a draw bounded by the
number of eligible sites.

Print peak * d + id, where peak is the largest total weight and id
is the smallest zero-based depot number reaching that weight. Even
if a single depot receives everything its load is at most 17,825,792.
The encoded answer is below 2**44.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("global", "local")
SEED = 0xB2F50D9674113A8B
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
DEPOT_DIVISOR = 6
WEIGHT_PERIOD = 16
HOT_PERIOD = 3
HOT_DIVISOR = 16
BLOCK = 4096
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "grouped")
COMMANDS = trial.solver_commands("depotload", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "depotload-inputs.json.gz"
ARCHIVE = model.HERE / "depotload.json.gz"
REGISTRATION = "570d0691c7b8da218c3ad800ce4f22d4b074ec1d05a8f88272bc04f0e128e22a"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return (bound * (state >> 32)) >> 32

    count = max(1, n // DEPOT_DIVISOR)
    depots = array("I", (draw(count) for _ in range(n)))
    sites = array("I")
    width = BLOCK if order == "local" else n
    for first in range(0, n, width):
        length = min(width, n - first)
        hot = max(1, length // HOT_DIVISOR)
        for i in range(first, first + length):
            bound = hot if (i + 1) % HOT_PERIOD == 0 else length
            sites.append(first + draw(bound))
    return count, depots, sites


def peak_load(count, depots, sites):
    loads = array("I", [0]) * count
    for i, site in enumerate(sites):
        loads[depots[site]] += 1 + i % WEIGHT_PERIOD
    peak = max(loads)
    return peak * count + loads.index(peak)


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid depot load parameters")
    return peak_load(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown depot load sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("depotload.cpp", "depotload.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         depot_divisor=DEPOT_DIVISOR, weight_period=WEIGHT_PERIOD,
                         hot_period=HOT_PERIOD, hot_divisor=HOT_DIVISOR, block=BLOCK)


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
