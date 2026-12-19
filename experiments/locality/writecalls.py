"""Compare writing the state after each switch command one byte or one block at a time."""
from itertools import pairwise, product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x235B3F57
SIZES = (4096, 16384, 49152)
COMPILERS = ("gcc", "clang")
METHODS = ("byte", "buffer")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple((n,) for n in SIZES)
INPUTS = model.HERE / "writecalls-inputs.json.gz"
ARCHIVE = model.HERE / "writecalls.json.gz"
REGISTRATION = "6ac9b90d43fa0e5b5f296a183121ef5f0bfc50eb85cc873a091a6eedf1cc6a5d"
PIN = "081447d917cfa5094a5f6dd7402e5259af01fcb77f9436e7862c6310244bebc8"


def generate(n):
    require(type(n) is int and n in SIZES, "unknown output length")
    rng = Random(SEED)
    # Choose the answer first. A change from the preceding state requires a toggle.
    states = bytes(48 + rng.getrandbits(1) for _ in range(n - 1))
    commands = bytes(49 if a != b else 48 for a, b in pairwise(b"0" + states))
    return commands + b"\n", states + b"\n"


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DBUFFERED"] if method == "buffer" else []), "writecalls.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("writecalls.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-byte/{n}", f"{c}-buffer/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{b}/{n}", f"{b}/{m}") for b, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.TRAFFIC),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
