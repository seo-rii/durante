"""Compare reading one byte per call and reading a block at a time."""
from itertools import pairwise, product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x451DEF13
SIZES = (8192, 32768, 131089)
RUNS = ((4096, 21), (20480, 29), (69632, 37))
COMPILERS = ("gcc", "clang")
METHODS = ("byte", "buffer")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple((n,) for n in SIZES)
INPUTS = model.HERE / "readcalls-inputs.json.gz"
ARCHIVE = model.HERE / "readcalls.json.gz"
REGISTRATION = "e9458b4a1eeac47ef989068f9d5087e3d6e03b5b1d7dc5bf2ad669e0a93ccb35"
PIN = "364b7b0649af2594b82e99c7c75e4efee78c623b330aabc0aef05b7a1043d32b"


def generate(n):
    require(type(n) is int and n in SIZES, "unknown input length")
    rng = Random(SEED)
    bits = bytearray(48 + rng.getrandbits(1) for _ in range(n))
    # Extend the same stream. Each new maximum crosses a 4096-byte boundary.
    for center, half in RUNS:
        if center < n:
            bits[center - half - 1:center + half + 1] = b"0" + b"1" * (2 * half) + b"0"
    longest = max(map(len, bits.split(b"0")))
    return bytes(bits) + b"\n", f"{longest}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DBUFFERED"] if method == "buffer" else []), "readcalls.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("readcalls.cpp",), COMMANDS, samples, seed=SEED, runs=[list(r) for r in RUNS])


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


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ROTATION),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
