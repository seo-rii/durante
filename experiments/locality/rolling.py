"""Compare a monotone deque and block maxima on long prefixes of the same stream."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


WIDTH = 1024
SEED = 0xC0FFEE
SIZES = (500_000, 3_000_000, 14_000_000)
ANSWERS = {
    500_000: 2_140_740_526_582_555,
    3_000_000: 12_867_630_091_655_556,
    14_000_000: 60_066_078_755_370_262,
}
COMPILERS = ("gcc", "clang")
METHODS = ("deque", "blocks")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple((n,) for n in SIZES)
INPUTS = model.HERE / "rolling-inputs.json.gz"
ARCHIVE = model.HERE / "rolling.json.gz"
REGISTRATION = "45b4b142936265af0baeb967b42269b0eddfdb4bf2e6cc86d517e0cd05e9c65b"
PIN = "01bbea3bbd15412687a583adf0e2c6babd860b0564bb3edb878765dd763fa721"


def total_maxima(n, seed):
    """Recompute a known answer by rescanning the window whenever its peak expires."""
    require(WIDTH <= n <= 14_000_000 and 0 <= seed < 2**32, "invalid stream")
    window = [0] * WIDTH
    total = peak = 0
    for i in range(n):
        slot = i % WIDTH
        leaving = window[slot]
        window[slot] = seed
        if seed >= peak:
            peak = seed
        elif leaving == peak:
            peak = max(window)
        if i >= WIDTH - 1:
            total += peak
        seed = (1_664_525 * seed + 1_013_904_223) & 0xFFFFFFFF
    return total


def generate(n):
    require(n in SIZES, "unknown stream sample")
    return f"{n} {SEED}\n".encode("ascii"), f"{ANSWERS[n]}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DBLOCKS"] if method == "blocks" else []), "rolling.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("rolling.cpp",), COMMANDS, samples, seed=SEED, width=WIDTH)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-deque/{n}", f"{c}-blocks/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{b}/{n}", f"{b}/{m}") for b, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FEEDBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
