"""Score every endpoint of a strictly increasing subsequence with repeated ranks."""
from bisect import bisect_left
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


RANKS = 32768
SEED = 0x62C7D253
SIZES = (65536, 262144, 1048576)
ORDERS = ("ordered", "shuffled")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("search", "fenwick")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "tails-inputs.json.gz"
ARCHIVE = model.HERE / "tails.json.gz"
REGISTRATION = "12a87224b60b92539720bbefd069d5f4fadb78725b013be030f9132e04106045"
PIN = "06df2c051a737cb6824f9e732fbd6e14580efe40fb450e3b1c22b211c32f58df"


def endpoints(n, ranks, seed, shuffled):
    """Sweep ranks instead of time. Tied entries visit latest positions first."""
    require(type(n) is int and 1 <= n <= 1048576 and n.bit_count() == 1
            and type(ranks) is int and 1 <= ranks <= min(n, 65536) and ranks.bit_count() == 1
            and type(seed) is int and 0 <= seed < 2**32
            and type(shuffled) is int and shuffled in (0, 1), "invalid subsequence parameters")
    copies = n // ranks
    if not shuffled:
        # All copies of rank j - 1 have length j.
        checksum = sum(j * (copies * copies * (j - 1) + copies * (copies + 1) // 2)
                       for j in range(1, ranks + 1))
        return ranks, copies, checksum

    a_inv = pow(0x7FEB352D, -1, n)
    b_inv = pow(0x846CA68B, -1, n)

    def position(slot):
        x = slot * b_inv % n
        return ((x ^ (x >> 10)) - seed) * a_inv % n

    earliest = []
    count = checksum = 0
    for first in range(0, n, copies):
        for i in sorted(map(position, range(first, first + copies)), reverse=True):
            level = bisect_left(earliest, i)
            if level == len(earliest):
                earliest.append(i)
                count = 0
            else:
                earliest[level] = i
            count += level + 1 == len(earliest)
            checksum += (i + 1) * (level + 1)
    return len(earliest), count, checksum


@lru_cache(maxsize=len(SAMPLES))
def expected(n, mode):
    best, count, checksum = endpoints(n, RANKS, SEED, mode)
    return f"{best} {count} {checksum}\n".encode("ascii")


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown subsequence sample")
    mode = ORDERS.index(order)
    text = f"{n} {RANKS} {SEED} {mode}\n"
    return text.encode("ascii"), expected(n, mode)


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "fenwick"] if method == "fenwick" else []), "tails.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DFENWICK"] if method == "fenwick" else []), "tails.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("tails.cpp", "tails.rs"), COMMANDS, samples, ranks=RANKS, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-search/{n}/{o}", f"{c}-fenwick/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.RECURRENCE),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
