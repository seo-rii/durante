"""Insertion and deletion distance by rolling rows or Myers diagonal frontiers."""
from itertools import pairwise, product

from . import common, default_model as model, walk_measure as trial
from collect import require


SIZES = (768, 3072, 6000)
SEEDS = (0x5F3759DF, 0x9E3779B9)
BLOCK = 128
ORDERS = ("near", "far")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("row", "myers")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "edits-inputs.json.gz"
ARCHIVE = model.HERE / "edits.json.gz"
REGISTRATION = "39515e88b5d665f0af3d49dbdf9bb294dfb3582a03a74d4a5592badae992c249"
PIN = "0ecab53e28e509a6ffdf5d70e06b34cfe272fd4b277c286ffc0207de780be458"


def distance(a, b):
    """Count the symbols outside a longest common subsequence using bitsets."""
    require(all(type(s) is bytes and 1 <= len(s) <= 6000 and s.isalpha() and s.isupper()
                for s in (a, b)), "invalid edit words")
    masks = {}
    for i, c in enumerate(b):
        masks[c] = masks.get(c, 0) | (1 << i)
    rises = 0
    for c in a:
        x = rises | masks.get(c, 0)
        rises = x & ~(x - ((rises << 1) | 1))
    return len(a) + len(b) - 2 * rises.bit_count()


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown edit sample")
    a = common.word(n, SEEDS[0])
    if order == "near":
        b = b"".join(a[i + 1:i + BLOCK] + a[i:i + 1] for i in range(0, n, BLOCK))
    else:
        b = common.word(n, SEEDS[1])
    return a + b"\n" + b + b"\n", f"{distance(a, b)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "myers"] if method == "myers" else []), "edits.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DMYERS"] if method == "myers" else []), "edits.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("edits.cpp", "edits.rs"), COMMANDS, samples,
                         seeds=list(SEEDS), block=BLOCK)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-row/{n}/{o}", f"{c}-myers/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/near", f"{b}/{n}/far") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.RECURRENCE),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
