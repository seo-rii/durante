"""Count pairs of rounds by comparing combined win rates with division or cross products."""
from itertools import pairwise, product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xD704E693
SIZES = (1440, 2880, 4080)
GAPS = ("near", "wide")
LAYOUTS = ("ordered", "shuffle")
COMPILERS = ("gcc", "clang")
METHODS = ("divide", "cross")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, GAPS, LAYOUTS))
INPUTS = model.HERE / "fractions-inputs.json.gz"
ARCHIVE = model.HERE / "fractions.json.gz"
REGISTRATION = "3865dd4598e60561359cd2a2e9615604cbcd80ad63b0181777eda1cdeff17f51"
PIN = "685eeb6084efafe59abdb0034647c85a1c9d9d588d232769c6a0a906ea8c6fdb"


def winning_pairs(n):
    """The 15 equal blocks have opposite partners except for the central block."""
    require(n > 0 and n % 15 == 0, "expected 15 equal blocks")
    m = n // 15
    ties = 7 * m * m + m * (m - 1) // 2
    return (n * (n - 1) // 2 - ties) // 2


def generate(n, gap, layout):
    require((n, gap, layout) in SAMPLES, "unknown fractions sample")
    rng = Random(SEED ^ n)
    rows = []
    for i in range(n):
        wins = rng.randrange(4_000_000, 6_000_000)
        losses = rng.randrange(1_000_000, 2_000_000)
        block = i // (n // 15) - 7
        if gap == "near":
            # One perfect round makes cross products differ by exactly one
            # when paired with a round from either adjacent block.
            losses = 0 if i == n // 2 else 1
            extra = block
        else:
            extra = block * 250_000
        rows.append((wins, wins + losses, wins + extra, wins + extra + losses))
    if layout == "shuffle":
        rng.shuffle(rows)
    wire = f"{n}\n" + "".join(f"{a} {b} {c} {d}\n" for a, b, c, d in rows)
    return wire.encode("ascii"), f"{winning_pairs(n)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DCROSS"] if method == "cross" else []), "fractions.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = (("/".join(map(str, args)), *generate(*args)) for args in SAMPLES)
    return trial.prepare(root, ("fractions.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, gap, layout in SAMPLES:
            yield f"{build}/{n}/{gap}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-divide/{n}/{g}/{s}", f"{c}-cross/{n}/{g}/{s}")
                 for c in compilers for n, g, s in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    layouts = ((f"{b}/{n}/{g}/ordered", f"{b}/{n}/{g}/shuffle") for b, n, g in product(BUILDS, SIZES, GAPS))
    gaps = ((f"{b}/{n}/near/{s}", f"{b}/{n}/wide/{s}") for b, n, s in product(BUILDS, SIZES, LAYOUTS))
    sizes = ((f"{b}/{n}/{g}/{s}", f"{b}/{m}/{g}/{s}")
             for b, (n, m), g, s in product(BUILDS, pairwise(SIZES), GAPS, LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=trial.contrasts(timings, layouts), gaps=trial.contrasts(timings, gaps),
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ARITHMETIC),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
