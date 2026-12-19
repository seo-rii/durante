"""Count equal-key pairs as the direct-address table outgrows the input."""
from collections import Counter
from itertools import pairwise, product
from math import comb

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x4E8D5117
SIZES = (65536, 524288)
RANGES = (16, 524288, 16777216)
SAMPLES = tuple(product(SIZES, RANGES))
COMPILERS = ("gcc", "rust")
METHODS = ("table", "sorted")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "paircounts-inputs.json.gz"
ARCHIVE = model.HERE / "paircounts.json.gz"
REGISTRATION = "27e6e84446fedda1da579021adeb1945d27f5710f87f58307c6a69ce1163cab8"
PIN = "048d412c92fade4efc31861043937d6f7fb9d95b738d06a4cc972564dc051ffe"


def keys(n, k, state):
    for _ in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        yield state * k // 2**32


def pairs(n, k, seed):
    """Sum the number of two-element subsets for each observed key."""
    require(type(n) is int and 1 <= n <= 524288 and type(k) is int and 1 <= k <= 16777216
            and type(seed) is int and 0 <= seed < 2**32, "invalid pair count parameters")
    counts = Counter(keys(n, k, seed))
    return sum(comb(count, 2) for count in counts.values())


def generate(n, k):
    require((n, k) in SAMPLES, "unknown pair count sample")
    return f"{n} {k} {SEED}\n".encode("ascii"), f"{pairs(n, k, SEED)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "sorted"] if method == "sorted" else []), "paircounts.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DSORTED"] if method == "sorted" else []), "paircounts.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{k}", *generate(n, k)) for n, k in SAMPLES)
    return trial.prepare(root, ("paircounts.cpp", "paircounts.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build, n, k in product(BUILDS, SIZES, RANGES):
        yield f"{build}/{n}/{k}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-table/{n}/{k}", f"{c}-sorted/{n}/{k}") for c, n, k in product(compilers, SIZES, RANGES))
        return trial.contrasts(timings, pairs, choices=True)

    ranges = ((f"{b}/{n}/{k}", f"{b}/{n}/{r}") for b, n, (k, r) in product(BUILDS, SIZES, pairwise(RANGES)))
    sizes = ((f"{b}/{n}/{k}", f"{b}/{m}/{k}") for b, (n, m), k in product(BUILDS, pairwise(SIZES), RANGES))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                ranges=trial.contrasts(timings, ranges), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ROTATION),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
