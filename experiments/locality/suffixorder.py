"""Sort every cyclic rotation lexicographically, breaking ties by starting position.

Read N, a period dividing N and a nonzero xorshift32 seed. The top
two bits after each update give the next character of a four-letter
alphabet. Repeat the generated period to length N. Print the sum of
rank times starting position, counting both from one.
"""
from collections import defaultdict
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xA4093823
PERIOD = 32
SIZES = (1024, 8192, 65536)
ORDERS = ("global", "periodic")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("compare", "counting")
COMMANDS = trial.solver_commands("suffixorder", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "suffixorder-inputs.json.gz"
ARCHIVE = model.HERE / "suffixorder.json.gz"
REGISTRATION = "158204054775050fe478a7e5f6c4d5e2a6afcc10ff946d224ed7fde211f54b82"
PIN = None


def solve(n, period, seed):
    """Refine equal prefixes by eight bytes at a time without materializing N rotations."""
    require(all(type(x) is int for x in (n, period, seed)) and 1 <= period <= n <= 65536
            and n % period == 0 and 0 < seed < 2**32, "invalid rotation parameters")
    word = bytearray()
    for _ in range(period):
        seed ^= (seed << 13) & 0xffffffff
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xffffffff
        word.append(seed >> 30)
    data = bytes(word) * (n // period + 1)
    pending = [(range(n), 0)]
    rank = total = 0
    while pending:
        starts, offset = pending.pop()
        # One period decides the order. Equal buckets retain input order.
        if len(starts) == 1 or offset == period:
            for i in starts:
                rank += 1
                total += rank * (i + 1)
            continue
        end = min(period, offset + 8)
        groups = defaultdict(list)
        for i in starts:
            groups[data[i + offset:i + end]].append(i)
        pending.extend((groups[k], end) for k in sorted(groups, reverse=True))
    return total


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown rotation sample")
    period = n if order == "global" else PERIOD
    return f"{n} {period} {SEED}\n".encode(), f"{solve(n, period, SEED)}\n".encode()


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("suffixorder.cpp", "suffixorder.rs"), COMMANDS, samples,
                         seed=SEED, period=PERIOD)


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
