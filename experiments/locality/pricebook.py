"""Total the retail charges for an order of n items, including repeated SKUs.

Read n, order and seed as ASCII whitespace-separated fields. The
numbers are unsigned decimal integers with 1 <= n <= 2**21 and
0 <= seed < 2**64. Start the state at seed. For each draw with bound b,
replace the state by (6364136223846793005 * state + 1442695040888963407)
modulo 2**64 and return floor(b * (state >> 32) / 2**32).

There are t = max(1, n//4) price tiers. Draw a price of 1 + draw(1000000)
in cents for each tier in order. Then draw a tier with bound t for each
SKU from 0 to n-1. Draw n purchased SKUs with replacement. In global
order draw from all n SKUs. In local order purchase i (zero based)
draws within its aligned block of 1024 SKUs, truncating the last block
at n. Add the first SKU of the block to a draw bounded by its length.

Print the total in cents. Even the largest order costs less than 2**41.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("global", "local")
SEED = 0x5D0B41E6937AC2F1
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
TIER_DIVISOR = 4
MAX_PRICE = 1_000_000
BLOCK = 1024
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "prepriced")
COMMANDS = trial.solver_commands("pricebook", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "pricebook-inputs.json.gz"
ARCHIVE = model.HERE / "pricebook.json.gz"
REGISTRATION = "109a006bbe85fda81f3b9ff26d9166b01c08bd3b085cc06e57c6faf6c2dc6543"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return (bound * (state >> 32)) >> 32

    count = max(1, n // TIER_DIVISOR)
    prices = array("I", (1 + draw(MAX_PRICE) for _ in range(count)))
    tiers = array("I", (draw(count) for _ in range(n)))
    purchases = array("I")
    width = BLOCK if order == "local" else n
    for first in range(0, n, width):
        length = min(width, n - first)
        purchases.extend(first + draw(length) for _ in range(length))
    return prices, tiers, purchases


def total_cents(prices, tiers, purchases):
    """Aggregate quantities by tier and charge each tier once."""
    quantities = array("I", [0]) * len(prices)
    for sku in purchases:
        quantities[tiers[sku]] += 1
    return sum(price * count for price, count in zip(prices, quantities, strict=True))


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid price book parameters")
    return total_cents(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown price book sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("pricebook.cpp", "pricebook.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         tier_divisor=TIER_DIVISOR, max_price=MAX_PRICE, block=BLOCK)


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
