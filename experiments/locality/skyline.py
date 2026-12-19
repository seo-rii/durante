"""Largest histogram rectangle with the same bars in four different orders."""
from itertools import pairwise, product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x78094A61
SIZES = (24000, 72000, 216000)
LEVELS = 1000
LAYOUTS = ("plateau", "saw", "reverse", "random")
LAYOUT_PAIRS = (("plateau", "saw"), ("saw", "reverse"), ("saw", "random"))
COMPILERS = ("gcc", "rust")
METHODS = ("stack", "jump")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LAYOUTS))
INPUTS = model.HERE / "skyline-inputs.json.gz"
ARCHIVE = model.HERE / "skyline.json.gz"
REGISTRATION = "46eb550b4a522d51066b8ca46a3106db47f4c1d7c9aa95331dda8df3ad8fe82a"
PIN = "4931461340212404720f453a9ec724d8e8cec709fd4ebf26d853981bb6885b10"


def area(heights):
    """Activate bars from highest to lowest. Join the intervals on either side."""
    lengths = [0] * (len(heights) + 2)
    best = 0
    for i in sorted(range(len(heights)), key=heights.__getitem__, reverse=True):
        # A neighbor of an inactive bar is either inactive or an endpoint.
        # Only the two outer endpoints will be consulted after the merge.
        left, right = lengths[i], lengths[i + 2]
        width = left + 1 + right
        lengths[i + 1 - left] = lengths[i + 1 + right] = width
        best = max(best, heights[i] * width)
    return best


def generate(n, layout):
    require((n, layout) in SAMPLES and n % LEVELS == 0, "unknown skyline sample")
    heights = [1001 * i for i in range(LEVELS)] * (n // LEVELS)
    if layout == "plateau":
        heights.sort()
    elif layout == "reverse":
        heights.reverse()
    elif layout == "random":
        Random(SEED ^ n).shuffle(heights)
    text = f"{n}\n" + " ".join(f"{h:06d}" for h in heights) + "\n"
    return text.encode("ascii"), f"{area(heights)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "jump"] if method == "jump" else []), "skyline.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DJUMP"] if method == "jump" else []), "skyline.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{layout}", *generate(n, layout)) for n, layout in SAMPLES)
    return trial.prepare(root, ("skyline.cpp", "skyline.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, layout in SAMPLES:
            yield f"{build}/{n}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-stack/{n}/{layout}", f"{c}-jump/{n}/{layout}")
                 for c in compilers for n, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def layouts(builds):
        pairs = ((f"{b}/{n}/{first}", f"{b}/{n}/{second}")
                 for b, n, (first, second) in product(builds, SIZES, LAYOUT_PAIRS))
        return trial.contrasts(timings, pairs)

    sizes = ((f"{b}/{n}/{layout}", f"{b}/{m}/{layout}")
             for b, (n, m), layout in product(BUILDS, pairwise(SIZES), LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=layouts(BUILDS), by_build={b: layouts([b]) for b in BUILDS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.PHASE),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
