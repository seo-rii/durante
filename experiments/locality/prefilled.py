"""Compare updating a prefilled tariff table with adding the baseline at each visit."""
from collections import Counter
from itertools import pairwise, product
from math import comb

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x721BB311
VISITS = 262147
SIZES = (4096, 1048576, 16777216)
SAMPLES = tuple((n,) for n in SIZES)
COMPILERS = ("gcc", "rust")
METHODS = ("eager", "lazy")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "prefilled-inputs.json.gz"
ARCHIVE = model.HERE / "prefilled.json.gz"
REGISTRATION = "26e81793b759df23f8bfd53709834ab9c6f2fcd82a220b507349d5d59b29e6bb"
PIN = "69cfd70283d97e120c574579364a4de123d1be032413a3e90cfb98edf86221da"


def stations(n, visits, state):
    for _ in range(visits):
        state = (22695477 * state + 1) % 2**32
        yield state * n // 2**32


def total(n, visits, seed):
    """Group by station. Each unordered pair of visits causes one surcharge."""
    require(type(n) is int and 1 <= n <= 16777216 and type(visits) is int and 1 <= visits <= 524288
            and type(seed) is int and 0 <= seed < 2**32, "invalid station parameters")
    counts = Counter(stations(n, visits, seed))
    return sum((7 * station + 11) * count + comb(count, 2) for station, count in counts.items())


def generate(n):
    require(type(n) is int and n in SIZES, "unknown station sample")
    result = total(n, VISITS, SEED)
    return f"{n} {VISITS} {SEED}\n".encode("ascii"), f"{result}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "lazy"] if method == "lazy" else []), "prefilled.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DLAZY"] if method == "lazy" else []), "prefilled.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("prefilled.cpp", "prefilled.rs"), COMMANDS, samples, visits=VISITS, seed=SEED)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-eager/{n}", f"{c}-lazy/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{build}/{n}", f"{build}/{m}") for build, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.TRAFFIC),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
