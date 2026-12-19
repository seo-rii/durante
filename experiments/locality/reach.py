"""Count distinct positive subset sums with one byte or one bit per sum."""
from itertools import pairwise, product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xF30A26D1
SIZES = (8191, 32768, 65573)
LAYOUTS = ("aligned", "skew", "mixed", "grouped")
LAYOUT_PAIRS = (("aligned", "skew"), ("aligned", "mixed"), ("mixed", "grouped"))
COMPILERS = ("gcc", "rust")
METHODS = ("byte", "word")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LAYOUTS))
INPUTS = model.HERE / "reach-inputs.json.gz"
ARCHIVE = model.HERE / "reach.json.gz"
REGISTRATION = "b1c1e43d4fb23277e5c5c85c9533beeba8d2480f4113a97bac8430d068194c75"
PIN = "7f0cca6bd20aaebee105a3b9009ae328f3f22867e69e3bc438f1931f742def59"


def count(limit, weights):
    """Keep bit 0 for the empty subset until all items have been processed."""
    bits = 1
    mask = (1 << (limit + 1)) - 1
    for weight in weights:
        bits |= (bits << weight) & mask
    return bits.bit_count() - 1


def generate(limit, layout):
    require((limit, layout) in SAMPLES, "unknown subset sum sample")
    weights = []
    for k in range(1, 33):
        # Move each pair in opposite directions to preserve its sum.
        offset = int(layout == "skew" or (layout in ("mixed", "grouped") and k % 2 == 0))
        weights.extend([64 * k - offset, 64 * k + offset] * 7)
    Random(SEED).shuffle(weights)
    if layout == "grouped":
        weights.sort(key=lambda weight: weight % 64 != 0)
    text = f"{len(weights)} {limit}\n" + " ".join(f"{w:04d}" for w in weights) + "\n"
    return text.encode("ascii"), f"{count(limit, weights)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "word"] if method == "word" else []), "reach.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DWORD"] if method == "word" else []), "reach.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{limit}/{layout}", *generate(limit, layout)) for limit, layout in SAMPLES)
    return trial.prepare(root, ("reach.cpp", "reach.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for limit, layout in SAMPLES:
            yield f"{build}/{limit}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-byte/{n}/{layout}", f"{c}-word/{n}/{layout}")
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
