"""Count primes up to a limit with flat or segmented odd-number storage."""
from itertools import pairwise, product
from math import isqrt

from . import default_model as model, walk_measure as trial
from collect import require


SIZES = (4_000_000, 25_000_000, 80_000_000)
COMPILERS = ("gcc", "clang")
METHODS = ("plain", "segment")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple((n,) for n in SIZES)
INPUTS = model.HERE / "primes-inputs.json.gz"
ARCHIVE = model.HERE / "primes.json.gz"
REGISTRATION = "2b766adefc8c3c49edc955bd76bbce053ea5c6850e3c4ab7bc2bf47a58f1ff13"
PIN = "8d86e0c3888471fbba8c9a452dbb65fc2135708eee8cda4f39c0cbe5e87c9f3c"


def prime_count(n):
    """Subtract composites by least prime factor on the distinct quotients of n."""
    require(0 <= n <= 80_000_000, "invalid prime limit")
    if n < 2:
        return 0
    root = isqrt(n)
    quotients = [n // d for d in range(1, root + 1)]
    quotients.extend(range(min(root, quotients[-1] - 1), 0, -1))
    counts = {q: q - 1 for q in quotients}  # Initially all integers from 2 to q.
    for p in range(2, root + 1):
        before = counts[p - 1]
        if counts[p] == before:
            continue
        # In descending order counts[q // p] still represents the previous round.
        for q in quotients:
            if q < p * p:
                break
            counts[q] -= counts[q // p] - before
    return counts[n]


def generate(n):
    require(n in SIZES, "unknown prime sample")
    return f"{n}\n".encode("ascii"), f"{prime_count(n)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O3", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DSEGMENT"] if method == "segment" else []), "primes.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("primes.cpp",), COMMANDS, samples)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-plain/{n}", f"{c}-segment/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{b}/{n}", f"{b}/{m}") for b, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FEEDBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
