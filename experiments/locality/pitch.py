"""Measure fixed-stride channel scans with explicit indexing or direct traversal."""
from array import array
from functools import cache
from itertools import product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x2745C9B1
CHANNELS = 768
SIZES = (128, 1024)
PITCHES = (1, 2, 4, 8, 12, 16, 24, 32, 128, 256, 384, 768)
VISITS = 3 << 22
COMPILERS = ("gcc", "rust")
METHODS = ("plain", "checked")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, PITCHES))
INPUTS = model.HERE / "pitch-inputs.json.gz"
ARCHIVE = model.HERE / "pitch.json.gz"
REGISTRATION = "869b0ecb586731dcf4178f23e6e3b949a6449f128efd8136aee32edb41bc9eb1"
PIN = "1ea9b3ac7d6ca133f333bda3e332082b9b7acb667f58f00428987fe5b58579c5"


@cache
def recording(n):
    """Build one logical recording per size and fold the offsets by expanding the square."""
    rng = Random(SEED ^ n)
    q = VISITS // (n * CHANNELS)
    reference = array("I", (rng.getrandbits(12) for _ in range(n)))
    offsets = array("I", [0, 31])
    offsets.extend(rng.getrandbits(5) for _ in range(q - 2))
    linear = array("I")
    first, second = sum(offsets), sum(x*x for x in offsets)
    total = 0
    for ch in range(CHANNELS):
        values = array("I", (rng.getrandbits(12) for _ in range(n)))
        linear.extend(values)
        differences = [x - y for x, y in zip(values, reference, strict=True)]
        error = q * sum(d*d for d in differences) - 2 * first * sum(differences) + n * second
        total += (ch + 1) * error
    return reference, offsets, linear, f"{total}\n".encode()


def generate(n, pitch):
    require((n, pitch) in SAMPLES, "unknown pitch sample")
    reference, offsets, linear, answer = recording(n)
    words = array("I", [n, CHANNELS, pitch, len(offsets)]) + reference + offsets
    # Each frame of a group holds one sample from each of its channels.
    for group in range(0, CHANNELS, pitch):
        block = linear[group*n:(group+pitch)*n]
        for i in range(n):
            words.extend(block[i::n])
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), answer


def command(build):
    compiler, method = build.split("-")
    checked = method == "checked"
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings", *(["--cfg", "checked"] if checked else []),
                "pitch.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DCHECKED"] if checked else []), "pitch.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{p}", *generate(n, p)) for n, p in SAMPLES)
    return trial.prepare(root, ("pitch.cpp", "pitch.rs"), COMMANDS, samples,
                         visits=VISITS, channels=CHANNELS, seed=SEED)


def labels():
    for build in BUILDS:
        for n, p in SAMPLES:
            yield f"{build}/{n}/{p}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-plain/{n}/{p}", f"{c}-checked/{n}/{p}") for c in compilers for n, p in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def pitches(builds, sizes, steps):
        pairs = ((f"{b}/{n}/1", f"{b}/{n}/{p}") for b, n, p in product(builds, sizes, steps))
        return trial.contrasts(timings, pairs)

    steps = PITCHES[1:]
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                strides=pitches(BUILDS, SIZES, steps),
                by_build={b: pitches([b], SIZES, steps) for b in BUILDS},
                by_size={str(n): pitches(BUILDS, [n], steps) for n in SIZES},
                by_pitch={str(p): pitches(BUILDS, SIZES, [p]) for p in steps})


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ADAPTIVE),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
