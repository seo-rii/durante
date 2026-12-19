"""Count point pairs within a radius using square roots and squared distances."""
from itertools import pairwise, product
from math import isqrt
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xA45C312B
STEP = 30000
GRIDS = {768: (32, 24), 2048: (64, 32), 4096: (64, 64)}
SIZES = tuple(GRIDS)
RADII = (5 * STEP, 25 * STEP)
LAYOUTS = ("rows", "shuffle")
COMPILERS = ("gcc", "clang")
METHODS = ("sqrt", "squared")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, RADII, LAYOUTS))
INPUTS = model.HERE / "radius-inputs.json.gz"
ARCHIVE = model.HERE / "radius.json.gz"
REGISTRATION = "83ebdba9044d6b59861d5e0704c465c42e6cf0ad1fd1ff04bf744fb0d0563449"
PIN = "823cbaa5e57745911374c6ba50b0a10548582a2fb208e5348b3e9a706d67bb8f"


def lattice_pairs(width, height, step, radius):
    """Count relative displacements by their multiplicities using only integers."""
    require(width > 0 and height > 0 and step > 0 and radius >= 0, "invalid grid")
    total = 0
    for dx in range(min(width, radius // step + 1)):
        k = min(height - 1, isqrt(radius**2 - (dx * step)**2) // step)
        # For each column pair, sum height - dy over positive vertical
        # offsets. Distinct columns allow negative and zero offsets too.
        above = height * k - k * (k + 1) // 2
        total += (width - dx) * (height + 2 * above if dx else above)
    return total


def generate(n, radius, layout):
    require((n, radius, layout) in SAMPLES, "unknown radius sample")
    w, h = GRIDS[n]
    points = [((2 * x + 1 - w) * STEP // 2, (2 * y + 1 - h) * STEP // 2)
              for y in range(h) for x in range(w)]
    if layout == "shuffle":
        Random(SEED ^ n).shuffle(points)
    wire = f"{n} {radius}\n" + "".join(f"{x} {y}\n" for x, y in points)
    return wire.encode("ascii"), f"{lattice_pairs(w, h, STEP, radius)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DSQUARED"] if method == "squared" else []), "radius.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = (("/".join(map(str, args)), *generate(*args)) for args in SAMPLES)
    return trial.prepare(root, ("radius.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, r, layout in SAMPLES:
            yield f"{build}/{n}/{r}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-sqrt/{n}/{r}/{s}", f"{c}-squared/{n}/{r}/{s}")
                 for c in compilers for n, r, s in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    layouts = ((f"{b}/{n}/{r}/rows", f"{b}/{n}/{r}/shuffle") for b, n, r in product(BUILDS, SIZES, RADII))
    radii = ((f"{b}/{n}/{r}/{s}", f"{b}/{n}/{q}/{s}")
             for b, n, (r, q), s in product(BUILDS, SIZES, pairwise(RADII), LAYOUTS))
    sizes = ((f"{b}/{n}/{r}/{s}", f"{b}/{m}/{r}/{s}")
             for b, (n, m), r, s in product(BUILDS, pairwise(SIZES), RADII, LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=trial.contrasts(timings, layouts), radii=trial.contrasts(timings, radii),
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.PHASE),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
