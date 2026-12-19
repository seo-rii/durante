"""Count reachable pairs across graphs with matching outdegrees and different path lengths."""
from itertools import pairwise, product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xAC692FA4
SIZES = (1536, 3072, 6144)
BLOCK = 64
LAYOUTS = ("flat", "blocks", "striped", "chain")
LAYOUT_PAIRS = (("flat", "chain"), ("blocks", "chain"), ("blocks", "striped"))
COMPILERS = ("gcc", "rust")
METHODS = ("search", "bits")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LAYOUTS))
INPUTS = model.HERE / "closure-inputs.json.gz"
ARCHIVE = model.HERE / "closure.json.gz"
REGISTRATION = "ae5ae6f7c592f60ad1255fa6c9bbd05c0284f937f3a88404b6d72d309b0bfd86"
PIN = "a47e6ecb81ed73ae28c7cc0f04405e962d50c3b71814d71ecc8c305bb2ea9144"


def generate(n, layout):
    require((n, layout) in SAMPLES and n % (2 * BLOCK) == 0, "unknown closure sample")
    half = n // 2
    sinks = list(range(half, n))
    Random(SEED ^ n).shuffle(sinks)
    length = half if layout == "chain" else BLOCK
    step = half // BLOCK if layout == "striped" else 1
    lines = [f"{n} {n}\n"]
    for i in range(half):
        if layout == "flat":
            target = sinks[(i + 1) % half]
        elif (i // step + 1) % length == 0:
            # Close the last edge at the first vertex's sink, preserving acyclicity.
            target = sinks[i - (length - 1) * step]
        else:
            target = i + step
        lines.append(f"{i:04d} {target:04d}\n{i:04d} {sinks[i]:04d}\n")

    # In one chain each start reaches all later vertices and their sinks,
    # its own sink and the first sink, with one duplicate at the first start.
    count = n if layout == "flat" else half // length * (length * (length + 1) - 1)
    return "".join(lines).encode("ascii"), f"{count}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "bits"] if method == "bits" else []), "closure.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DBITS"] if method == "bits" else []), "closure.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{layout}", *generate(n, layout)) for n, layout in SAMPLES)
    return trial.prepare(root, ("closure.cpp", "closure.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, layout in SAMPLES:
            yield f"{build}/{n}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-search/{n}/{layout}", f"{c}-bits/{n}/{layout}")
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


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BALANCED),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
