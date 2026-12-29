"""Count zone changes between consecutive visits to network endpoints.

Read n, order and seed as three ASCII whitespace-separated fields.
The numbers are unsigned decimal integers with 1 <= n <= 2**21 and
0 <= seed < 2**64. Start at state = seed. For each draw with bound b,
replace state by (6364136223846793005 * state + 1442695040888963407)
modulo 2**64 and return floor(b * (state >> 32) / 2**32).

Draw a zone in 0..3 for each of ceil(n/3) devices, then a device for
each endpoint 0..n-1. Draw the first visit from all n endpoints.
In global order draw the remaining n-1 visits with replacement from
all n endpoints. In local order move around a ring of n endpoints.
With w = min(n, 257), each visit after the first goes to endpoint
(previous + draw(w) - floor(w/2)) modulo n.

Print the number of adjacent visits in different zones. A repeated
visit adds zero. There is no edge from the last visit to the first.
"""
from array import array
from functools import lru_cache
from itertools import groupby, product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("global", "local")
SEED = 0xA7681C5D4E27B903
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
DEVICE_DIVISOR = 3
ZONES = 4
WINDOW = 257
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "mapped")
COMMANDS = trial.solver_commands("zonecut", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "zonecut-inputs.json.gz"
ARCHIVE = model.HERE / "zonecut.json.gz"
REGISTRATION = "60c0f6df74b51e770154874f76fc7db39cf341cc0099637e4db5b1d901b7d2d2"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return ((state >> 32) * bound) >> 32

    count = (n + DEVICE_DIVISOR - 1) // DEVICE_DIVISOR
    zones = array("I", (draw(ZONES) for _ in range(count)))
    devices = array("I", (draw(count) for _ in range(n)))
    visits = array("I", [draw(n)])
    if order == "global":
        visits.extend(draw(n) for _ in range(n - 1))
    else:
        width = min(n, WINDOW)
        for _ in range(n - 1):
            visits.append((visits[-1] + draw(width) - width // 2) % n)
    return zones, devices, visits


def changes(zones, devices, visits):
    """Each run after the first starts with one zone crossing."""
    labels = (zones[devices[v]] for v in visits)
    return sum(1 for _ in groupby(labels)) - 1


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid zone walk parameters")
    return changes(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown zone walk sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("zonecut.cpp", "zonecut.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         device_divisor=DEVICE_DIVISOR, zones=ZONES, window=WINDOW)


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
