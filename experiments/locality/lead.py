"""Compare branching and arithmetic in a two-team scoring problem with streak bonuses."""
from array import array
from itertools import product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x7A3CE4F1
SIZES = (3072, 98304, 1572864)
DIVISORS = (2, 4)
VISITS = 3 << 22
PERIODS = {"short": 96, "long": 1536}
LAYOUTS = ("sorted", *PERIODS, "mixed")
COMPILERS = ("gcc", "clang")
METHODS = ("branch", "mask")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, DIVISORS, LAYOUTS))
INPUTS = model.HERE / "lead-inputs.json.gz"
ARCHIVE = model.HERE / "lead.json.gz"
REGISTRATION = "521904931d63dcdc4d4024746469daa4fcb3ddd653fda26f449e9bed6e0b4a0a"
PIN = "54719cc388c44c5d0578c0f4f20f0cbde6e10fc4fb6e451d2995fb88359a3e1f"


def generate(n, divisor, layout):
    """Keep each team's scores fixed. Only reorder complete games within a win rate."""
    require((n, divisor, layout) in SAMPLES, "unknown lead sample")
    q = VISITS // n
    period = PERIODS.get(layout, n)
    pattern = bytearray(period - period // divisor) + bytearray([1]) * (period // divisor)
    if layout != "sorted":
        Random(SEED ^ period ^ divisor).shuffle(pattern)

    # Both teams use each rank exactly once. Pair the lowest eighth with
    # themselves and rotate all other away ranks so the top home ranks win.
    ties, wins = n // 8, n // divisor
    low, high = 0, n - wins
    home, away = array("I"), array("I")
    rng = Random(SEED ^ n)
    bonuses = array("I", [0, (1 << 32) - 1])
    bonuses.extend(rng.getrandbits(32) for _ in range(q - 2))
    reward = sum(bonuses)
    total = run = 0
    for win in pattern * (n // period):
        if win:
            a, b = high, high - (n - wins) + ties
            high += 1
            run += 1
        else:
            a, b = low, low if low < ties else low + wins
            low += 1
            run = 0
        home.append(a * 0xffffffff // (n - 1))
        away.append(b * 0xffffffff // (n - 1))
        if win:
            total += run * (q * home[-1] + reward)
    words = array("I", [n, q]) + home + away + bonuses
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), f"{total % (1 << 64)}\n".encode()


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra",
            "-Werror", *(["-DMASK"] if method == "mask" else []), "lead.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{d}/{layout}", *generate(n, d, layout)) for n, d, layout in SAMPLES)
    return trial.prepare(root, ("lead.cpp",), COMMANDS, samples, visits=VISITS, periods=PERIODS, seed=SEED)


def labels():
    for build in BUILDS:
        for n, d, layout in SAMPLES:
            yield f"{build}/{n}/{d}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-branch/{n}/{d}/{layout}", f"{c}-mask/{n}/{d}/{layout}")
                 for c in compilers for n, d, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def orders(builds, layouts):
        pairs = ((f"{b}/{n}/{d}/{layout}", f"{b}/{n}/{d}/mixed")
                 for b, n, d, layout in product(builds, SIZES, DIVISORS, layouts))
        return trial.contrasts(timings, pairs)

    rates = ((f"{b}/{n}/2/{layout}", f"{b}/{n}/4/{layout}") for b, n, layout in product(BUILDS, SIZES, LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                periods=orders(BUILDS, PERIODS), by_build={b: orders([b], PERIODS) for b in BUILDS},
                mixed=orders(BUILDS, ["sorted"]), rates=trial.contrasts(timings, rates))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ADAPTIVE),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
