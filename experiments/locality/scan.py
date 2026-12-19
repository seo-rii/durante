"""Change the period of a conditional scan at a fixed histogram of outcome run lengths."""
from array import array
from itertools import pairwise, product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xA43149B7
SIZES = (8192, 65536, 524288)
DIVISORS = (2, 8)
LAYOUTS = ("sorted", "short", "long", "mixed")
VISITS = 1 << 24
SCALE = 4096
COMPILERS = ("gcc", "clang")
METHODS = ("if", "mask")
BUILDS = tuple(f"{compiler}-{method}" for compiler, method in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, DIVISORS, LAYOUTS))
INPUTS = model.HERE / "scan-inputs.json.gz"
ARCHIVE = model.HERE / "scan.json.gz"
REGISTRATION = "86c5581b9672383c83bf7876dcb6a143abbadbcc7facf4628d8fcc34911fbbd3"
PIN = "8c1eff7194e031a17e31f9523b966af1e5aa2a2fcc9e5d39c2d6a61c92a24991"


def run_lengths(period, divisor):
    """Redistribute the same two bags of run lengths within each period."""
    rng = Random(SEED ^ divisor)
    passes = 64 // divisor
    # Match the expected transition frequency 2p(1-p) for independent outcomes.
    runs = passes * (64 - passes) // 64

    def split(total):
        edges = [0, *sorted(rng.sample(range(1, total), runs - 1)), total]
        return [b - a for a, b in pairwise(edges)] * (period // 64)

    low, high = split(64 - passes), split(passes)
    rng = Random(SEED ^ period ^ divisor)
    rng.shuffle(low)
    rng.shuffle(high)
    return list(zip(low, high, strict=True))


def generate(n, divisor, layout):
    """Interleave two ascending streams. Every limit selects the same upper ranks."""
    require((n, divisor, layout) in SAMPLES, "unknown scan sample")
    selected, q = n // divisor, VISITS // n
    period = {"sorted": n, "short": 64, "long": 2048, "mixed": n}[layout]
    runs = [(n - selected, selected)] if layout == "sorted" else run_lengths(period, divisor)
    low, high = 0, n - selected
    words = array("I", [n, q])
    for _ in range(n // period):
        for a, b in runs:
            words.extend(range(low * SCALE, (low + a) * SCALE, SCALE))
            words.extend(range(high * SCALE, (high + b) * SCALE, SCALE))
            low += a
            high += b

    # The positive excesses are j * SCALE - offset, for j in 1..selected.
    linear = selected * (selected + 1) // 2
    squares = linear * (2 * selected + 1) // 3
    total = 0
    for i in range(q):
        offset = 17 * i % SCALE
        words.append((n - selected - 1) * SCALE + offset)
        total += SCALE**2 * squares - 2 * SCALE * offset * linear + selected * offset**2
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), f"{total % (1 << 64)}\n".encode()


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra",
            "-Werror", *(["-DMASK"] if method == "mask" else []), "scan.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{d}/{layout}", *generate(n, d, layout)) for n, d, layout in SAMPLES)
    return trial.prepare(root, ("scan.cpp",), COMMANDS, samples, visits=VISITS, scale=SCALE, seed=SEED)


def labels():
    for build in BUILDS:
        for n, d, layout in SAMPLES:
            yield f"{build}/{n}/{d}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-if/{n}/{d}/{layout}", f"{c}-mask/{n}/{d}/{layout}")
                 for c in compilers for n, d, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def order(builds, contrasts):
        pairs = ((f"{b}/{n}/{d}/{a}", f"{b}/{n}/{d}/{z}")
                 for b, n, d, (a, z) in product(builds, SIZES, DIVISORS, contrasts))
        return trial.contrasts(timings, pairs)

    periods = (("short", "long"), ("long", "mixed"), ("short", "mixed"))
    rates = ((f"{b}/{n}/2/{layout}", f"{b}/{n}/8/{layout}") for b, n, layout in product(BUILDS, SIZES, LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                periods=order(BUILDS, periods), mixed=order(BUILDS, (("sorted", "mixed"),)),
                rates=trial.contrasts(timings, rates), by_build={b: order([b], periods) for b in BUILDS})


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.REPAIRED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
