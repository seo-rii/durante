"""Count lattice paths with a row dependency or independent cells along a diagonal."""
from itertools import pairwise, product
from math import comb

from . import default_model as model, walk_measure as trial
from collect import require


MODULUS = 1_000_000_007
SIZES = (2048, 4096, 6144)
COMPILERS = ("gcc", "clang")
METHODS = ("row", "diagonal")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple((n,) for n in SIZES)
INPUTS = model.HERE / "paths-inputs.json.gz"
ARCHIVE = model.HERE / "paths.json.gz"
REGISTRATION = "ed0b129a785f4ace33cf23dfa2fa524b6551632d05c6b2fab7dc030abbb997de"
PIN = "78e558bafe20a2e08a957d6b42b3608b33c646e1902ffb7066a063f5a67ccffd"


def count(n):
    """Choose the positions of n rightward steps in a path of length 2n."""
    require(type(n) is int and 0 <= n <= 6144, "invalid grid size")
    return comb(2*n, n) % MODULUS


def generate(n):
    require((n,) in SAMPLES, "unknown grid sample")
    return f"{n}\n".encode("ascii"), f"{count(n)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DDIAGONAL"] if method == "diagonal" else []), "paths.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("paths.cpp",), COMMANDS, samples, modulus=MODULUS)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-row/{n}", f"{c}-diagonal/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{b}/{n}", f"{b}/{m}") for b, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FEEDBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
