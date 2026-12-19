"""Compare disjoint sets with and without path halving as a network expands."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xB07E17A5
QUERIES = 16
SIZES = (4096, 32768, 131072)
ANSWERS = {4096: 1_145_063_202, 32768: 72_432_358_709, 131072: 1_160_190_903_585}
COMPILERS = ("gcc", "rust")
METHODS = ("plain", "halve")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple((n,) for n in SIZES)
INPUTS = model.HERE / "connectivity-inputs.json.gz"
ARCHIVE = model.HERE / "connectivity.json.gz"
REGISTRATION = "c8245681ccba9accef117bef297a6f3ba2f320fceee7fc8ef8d43e749448c244"
PIN = "450ae19af9525b74693a29f62d639ed836921932d25331f197c971f52be91c0e"


def connected(t, a, b):
    """The highest bit where a vertex differs from t determines its component."""
    return (a ^ t).bit_length() == (b ^ t).bit_length()


def total(n, seed):
    require(type(n) is int and 1 <= n <= 131072 and type(seed) is int and 0 <= seed < 2**32,
            "invalid network parameters")
    answer = query = 0
    for t in range(1, n + 1):
        for _ in range(QUERIES):
            seed = (1664525 * seed + 1013904223) % 2**32
            a = seed * t // 2**32
            seed = (1664525 * seed + 1013904223) % 2**32
            b = seed * t // 2**32
            query += 1
            if connected(t, a, b):
                answer += query
    return answer


def generate(n):
    require(type(n) is int and n in SIZES, "unknown network sample")
    return f"{n} {SEED}\n".encode("ascii"), f"{ANSWERS[n]}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "halve"] if method == "halve" else []), "connectivity.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DHALVE"] if method == "halve" else []), "connectivity.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("connectivity.cpp", "connectivity.rs"), COMMANDS, samples, seed=SEED, queries=QUERIES)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-plain/{n}", f"{c}-halve/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{b}/{n}", f"{b}/{m}") for b, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FEEDBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
