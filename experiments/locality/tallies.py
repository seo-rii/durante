"""Maintain cumulative event counts with a Fenwick tree or block totals."""
from bisect import bisect_right, insort
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x859EF744
PERIOD = 32768
DAYS = 16
SIZES = (256, 8192, 262144)
MIXES = ("updates", "queries")
SAMPLES = tuple(product(SIZES, MIXES))
COMPILERS = ("gcc", "rust")
METHODS = ("fenwick", "blocked")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "tallies-inputs.json.gz"
ARCHIVE = model.HERE / "tallies.json.gz"
REGISTRATION = "a933ed207bab438129b5bbc5b832daf99e8ce5b6d294c47c321e4186faa3c13e"
PIN = "28a8e23723594ae6e80a4174b7f5ef877f32ee2194f041e9c16bd54a973fa2c2"


def totals(n, period, days, seed, mix):
    """Rank reports in sorted event lists and sum their contributions across days."""
    require(type(n) is int and 1 <= n <= 262144 and n.bit_count() == 1
            and type(period) is int and 1 <= period <= 65536
            and type(days) is int and 1 <= days <= 65536 and period * days <= 1048576
            and type(seed) is int and 0 <= seed < 2**32
            and type(mix) is int and mix in (0, 1), "invalid event parameters")
    events = []
    reports = []
    state = seed
    for j in range(1, period + 1):
        state = (1664525 * state + 1013904223) % 2**32
        cell = (state // 16384) % n
        update = j % 64 != 0 if mix == 0 else j % 4 == 1
        if update:
            insort(events, cell)
        else:
            reports.append((j, cell, bisect_right(events, cell)))

    first = days * (days - 1) // 2
    second = days * (days - 1) * (2 * days - 1) // 6
    total = weighted = 0
    for j, cell, partial in reports:
        daily = bisect_right(events, cell)
        subtotal = days * partial + first * daily
        total += subtotal
        weighted += j * subtotal + period * (first * partial + second * daily)
    return total, weighted


@lru_cache(maxsize=len(SAMPLES))
def expected(n, mix):
    total, weighted = totals(n, PERIOD, DAYS, SEED, mix)
    return f"{total} {weighted}\n".encode("ascii")


def generate(n, mix):
    require(type(n) is int and (n, mix) in SAMPLES, "unknown event sample")
    mode = MIXES.index(mix)
    text = f"{n} {PERIOD} {DAYS} {SEED} {mode}\n"
    return text.encode("ascii"), expected(n, mode)


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "blocked"] if method == "blocked" else []), "tallies.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DBLOCKED"] if method == "blocked" else []), "tallies.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{m}", *generate(n, m)) for n, m in SAMPLES)
    return trial.prepare(root, ("tallies.cpp", "tallies.rs"), COMMANDS, samples,
                         period=PERIOD, days=DAYS, seed=SEED)


def labels():
    for build, n, mix in product(BUILDS, SIZES, MIXES):
        yield f"{build}/{n}/{mix}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-fenwick/{n}/{m}", f"{c}-blocked/{n}/{m}") for c, n, m in product(compilers, SIZES, MIXES))
        return trial.contrasts(timings, pairs, choices=True)

    mixes = ((f"{b}/{n}/updates", f"{b}/{n}/queries") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{m}", f"{b}/{k}/{m}") for b, (n, k), m in product(BUILDS, pairwise(SIZES), MIXES))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                mixes=trial.contrasts(timings, mixes), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.CURSORS),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
