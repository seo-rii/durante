"""Evaluate a long unsigned recurrence by single or composed updates."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
SEED = 0xDC51B067A97B4321
SIZES = (32_000_003, 250_000_005, 960_000_007)
SAMPLES = tuple((n,) for n in SIZES)
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "composed")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "affine-inputs.json.gz"
ARCHIVE = model.HERE / "affine.json.gz"
REGISTRATION = "b6da8020ee01a83ae34ece08c6b1b699e8a333a3a39541f295a259bdccabf641"
PIN = "6dec307d5d3cfc4ee39eec530b516931a53f807ce1a15c264e42a017dd7a6f8e"


def final_state(n, a, b, x):
    """Apply the nth power of the two-by-two transition matrix to (x, 1)."""
    require(type(n) is int and 0 <= n <= 1_000_000_000
            and all(type(v) is int and 0 <= v < 2**64 for v in (a, b, x)), "invalid recurrence parameters")

    def multiply(left, right):
        return tuple(tuple(sum(v * w for v, w in zip(row, col)) % 2**64 for col in zip(*right))
                     for row in left)

    power = ((a, b), (0, 1))
    vector = ((x,), (1,))
    while n:
        if n & 1:
            vector = multiply(power, vector)
        power = multiply(power, power)
        n >>= 1
    return vector[0][0]


def generate(n):
    require(type(n) is int and n in SIZES, "unknown recurrence sample")
    result = final_state(n, MULTIPLIER, INCREMENT, SEED)
    return f"{n} {MULTIPLIER} {INCREMENT} {SEED}\n".encode("ascii"), f"{result}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "composed"] if method == "composed" else []), "affine.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DCOMPOSED"] if method == "composed" else []), "affine.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("affine.cpp", "affine.rs"), COMMANDS, samples,
                         multiplier=MULTIPLIER, increment=INCREMENT, seed=SEED)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-direct/{n}", f"{c}-composed/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{build}/{n}", f"{build}/{m}") for build, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ROTATION),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
