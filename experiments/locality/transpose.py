"""Dense matrix transpose with unpadded and padded source strides."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x42F10BA3
SIZES = (256, 1024, 2048)
PADDING = (0, 1)
SAMPLES = tuple(product(SIZES, PADDING))
COMPILERS = ("gcc", "rust")
METHODS = ("plain", "blocked")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "transpose-inputs.json.gz"
ARCHIVE = model.HERE / "transpose.json.gz"
REGISTRATION = "a53d41dd772028b73dc641310c41d0d07be8930c538c6f9228d875b52b878fb0"
PIN = "88f015eeb98227afb27ef73799e8fb877da51487d423e8a8aa105c3c65d98af2"


def checksum(rows, cols, seed):
    """Weight each generated element by its destination position, without allocating either matrix."""
    require(type(rows) is int and 1 <= rows <= 2048 and type(cols) is int and 1 <= cols <= 2048
            and type(seed) is int and 0 <= seed < 2**32, "invalid matrix parameters")
    total = 0
    for i in range(rows):
        start = i * cols + 1
        for j in range(cols):
            value = (seed + (start + j) * 2654435761) & 0xffffffff
            total += (j * rows + i + 1) * value
    return total % 2**64


def generate(n, pad):
    require((n, pad) in SAMPLES, "unknown transpose sample")
    rows = 3 * n // 4
    result = checksum(rows, n, SEED)
    return f"{rows} {n} {pad} {SEED}\n".encode("ascii"), f"{result}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "blocked"] if method == "blocked" else []), "transpose.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DBLOCKED"] if method == "blocked" else []), "transpose.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{p}", *generate(n, p)) for n, p in SAMPLES)
    return trial.prepare(root, ("transpose.cpp", "transpose.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build, n, p in product(BUILDS, SIZES, PADDING):
        yield f"{build}/{n}/{p}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-plain/{n}/{p}", f"{c}-blocked/{n}/{p}") for c, n, p in product(compilers, SIZES, PADDING))
        return trial.contrasts(timings, pairs, choices=True)

    strides = ((f"{b}/{n}/0", f"{b}/{n}/1") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{p}", f"{b}/{m}/{p}") for b, (n, m), p in product(BUILDS, pairwise(SIZES), PADDING))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                strides=trial.contrasts(timings, strides), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ROTATION),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
