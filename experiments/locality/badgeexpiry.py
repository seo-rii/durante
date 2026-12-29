"""Count entry requests denied because a badge has expired.

Read n, order and seed as three ASCII whitespace-separated fields.
The numbers are unsigned decimal integers with 1 <= n <= 2**21 and
0 <= seed < 2**64. Starting at seed, each draw with bound b replaces
the state by (6364136223846793005 * state + 1442695040888963407)
modulo 2**64 and returns floor(b * (state >> 32) / 2**32).

Draw an expiry time with draw(n + 1) for each of d = ceil(n / 7)
issuing offices. Then assign each badge from 0 to n-1 to an office
with draw(d). Finally draw n badges with replacement. Request i
(zero based) uses draw(n) in global order. In local order, let
a = floor(i / 768) * 768 and use a + draw(min(768, n - a)).

Print the number of requests where i is at least the expiry time of
the badge's office. Expiry 0 denies every request at that office and
expiry n denies none. All indices, expiry times and the answer fit
unsigned 32-bit integers. The generator uses unsigned 64-bit arithmetic.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("global", "local")
SEED = 0xD796E30FCBA54861
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
OFFICE_DIVISOR = 7
BLOCK = 768
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "mapped")
COMMANDS = trial.solver_commands("badgeexpiry", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "badgeexpiry-inputs.json.gz"
ARCHIVE = model.HERE / "badgeexpiry.json.gz"
REGISTRATION = "98f0448552c9a66d42a6c32a3ab30fa4c1b4a78ada06f1ad00f99af1f47aa06d"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return ((state >> 32) * bound) >> 32

    count = (n + OFFICE_DIVISOR - 1) // OFFICE_DIVISOR
    expiry = array("I", (draw(n + 1) for _ in range(count)))
    offices = array("I", (draw(count) for _ in range(n)))
    requests = array("I")
    width = BLOCK if order == "local" else n
    for first in range(0, n, width):
        length = min(width, n - first)
        requests.extend(first + draw(length) for _ in range(length))
    return expiry, offices, requests


def denials(expiry, offices, requests):
    return sum(i >= expiry[offices[badge]] for i, badge in enumerate(requests))


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid badge expiry parameters")
    return denials(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown badge expiry sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("badgeexpiry.cpp", "badgeexpiry.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         office_divisor=OFFICE_DIVISOR, block=BLOCK)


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
