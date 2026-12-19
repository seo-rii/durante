"""Length of the longest common subsequence using one row or packed bit vectors."""
from bisect import bisect_left
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEEDS = (0x853C49E6, 0x97D223C1)
SIZES = (1024, 4096, 8193)
COMPILERS = ("gcc", "rust")
METHODS = ("row", "bits")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple((n,) for n in SIZES)
INPUTS = model.HERE / "common-inputs.json.gz"
ARCHIVE = model.HERE / "common.json.gz"
REGISTRATION = "019c9df8b192894d86d3ae99ae09ae9df73f90d81383a786ada3e604e3908f9d"
PIN = "06ff5a6f0f6d202b4fc62a2500677fafe5b0a3e2451e50da203c0b07d0a8bff1"


def word(n, seed):
    require(1 <= n <= 10_000 and 0 <= seed < 2**32, "invalid word parameters")
    result = bytearray()
    for _ in range(n):
        seed = (1_664_525 * seed + 1_013_904_223) % 2**32
        result.append(65 + (seed * 26 >> 32))
    return bytes(result)


def length(a, b):
    """Longest increasing sequence of matching positions in the second word."""
    positions = {}
    for i in reversed(range(len(b))):
        positions.setdefault(b[i], []).append(i)
    tails = []
    for char in a:
        # Descending positions prevent taking the same letter of a twice.
        for i in positions.get(char, ()):
            end = bisect_left(tails, i)
            if end == len(tails):
                tails.append(i)
            else:
                tails[end] = i
    return len(tails)


def generate(n):
    require(n in SIZES, "unknown subsequence sample")
    a, b = (word(n, seed) for seed in SEEDS)
    return a + b"\n" + b + b"\n", f"{length(a, b)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "bits"] if method == "bits" else []), "common.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DBITS"] if method == "bits" else []), "common.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("common.cpp", "common.rs"), COMMANDS, samples, seeds=list(SEEDS))


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-row/{n}", f"{c}-bits/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{b}/{n}", f"{b}/{m}") for b, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FEEDBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
