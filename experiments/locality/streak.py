"""Count valid subarrays on matched periodic, mixed and sorted arrays."""
from itertools import product
from random import Random
from struct import pack

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xAA207951
SIZES = (3483, 69660, 12538800)
VISITS = 12538800
PERIODS = (43, 129, 387, 1161)
PATTERNS = {f"p{p}": p for p in PERIODS}
LAYOUTS = ("ascending", "descending", *PATTERNS, "mixed")
ACCEPT = (1, 1, 1, 1, 1, 2, 2, 2, 3, 3, 4)
REJECT = (1, 1, 1, 1, 1, 2, 2, 2, 3, 3, 5)
COMPILERS = ("gcc", "clang")
METHODS = ("endpoints", "segments")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LAYOUTS))
INPUTS = model.HERE / "streak-inputs.json.gz"
ARCHIVE = model.HERE / "streak.json.gz"
REGISTRATION = "9f1ee5465fc70611a0bce1b5d9670db03695463eab245b8876a035ee51494b64"
PIN = "b3f0c809ff6f9831050940d7f815f8f4f1019594150e5c099a52b86624ebd6d6"


def interleave(period):
    """Shuffle positive run lengths on each side of the limit, preserving both histograms."""
    count = period // 43
    low, high = bytes(range(0, 126, 6)) * count, bytes(range(126, 253, 6)) * count
    good, bad = bytearray(ACCEPT) * count, bytearray(REJECT) * count
    rng = Random(SEED ^ period)
    rng.shuffle(good)
    rng.shuffle(bad)
    result = bytearray()
    i = j = 0
    for a, b in zip(good, bad, strict=True):
        result.extend(high[j:j+b])
        result.extend(low[i:i+a])
        i += a
        j += b
    return bytes(result)


def generate(n, layout):
    """Compute the exact number of intervals contained in the qualifying runs."""
    require((n, layout) in SAMPLES, "unknown streak sample")
    copies, q = n // 43, VISITS // n
    if layout in ("ascending", "descending"):
        values = b"".join(bytes([x]) * copies for x in range(0, 253, 6))
        if layout == "descending":
            values = values[::-1]
        length = sum(ACCEPT) * copies
        per_pass = length * (length + 1) // 2
    else:
        period = PATTERNS.get(layout, n)
        values = interleave(period) * (n // period)
        per_pass = copies * sum(x * (x + 1) // 2 for x in ACCEPT)
    limits = bytes(120 + i % 6 for i in range(q))
    return pack("<II", n, q) + values + limits, f"{q * per_pass}\n".encode()


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra",
            "-Werror", *(["-DSEGMENTS"] if method == "segments" else []), "streak.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{layout}", *generate(n, layout)) for n, layout in SAMPLES)
    return trial.prepare(root, ("streak.cpp",), COMMANDS, samples, visits=VISITS, periods=list(PERIODS), seed=SEED)


def labels():
    for build in BUILDS:
        for n, layout in SAMPLES:
            yield f"{build}/{n}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-endpoints/{n}/{layout}", f"{c}-segments/{n}/{layout}")
                 for c in compilers for n, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def orders(builds=BUILDS, sizes=SIZES, start=PATTERNS, end="mixed"):
        pairs = ((f"{b}/{n}/{layout}", f"{b}/{n}/{end}") for b, n, layout in product(builds, sizes, start))
        return trial.contrasts(timings, pairs)

    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                periods=orders(), by_period={p: orders(start=[p]) for p in PATTERNS},
                by_size={str(n): orders(sizes=[n]) for n in SIZES}, by_build={b: orders(builds=[b]) for b in BUILDS},
                sorted=orders(start=["ascending"]), direction=orders(start=["ascending"], end="descending"))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.COMBINED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
