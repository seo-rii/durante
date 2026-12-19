"""Compare vectorization settings for plain and conditional range products."""
from array import array
from functools import cache
from itertools import product
from random import Random
from struct import pack
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xF26143B9
SIZES = (3072, 49152, 393216)
ACTIVE = (1, 8)
VISITS = 18874368
MODES = ("dot", "branch", "mask", "gap")
COMPILERS = ("gcc", "clang")
SETTINGS = ("auto", "off")
BUILDS = tuple(f"{c}-{s}" for c, s in product(COMPILERS, SETTINGS))
SAMPLES = tuple(product(SIZES, ACTIVE, MODES))
INPUTS = model.HERE / "products-inputs.json.gz"
ARCHIVE = model.HERE / "products.json.gz"
REGISTRATION = "ac6979213a4beca9d2d9c58086c47ddcc1866d998260ccd598b96f7990142618"
PIN = "234d8cfd5ec1581d8ec84df363163006796222332cd5977b48c3343804e6554b"


@cache
def vectors(n, active):
    """Use one unordered pair at each index for both densities. Fold weights by block."""
    rng = Random(SEED ^ n)
    blocks, rounds = n // 16, VISITS // n
    offsets = [0] * blocks
    queries = array("I")
    for _ in range(rounds):
        cut = rng.randint(blocks // 4, 3 * blocks // 4)
        offsets[cut] += 1
        queries.extend((0, 16 * cut, 16 * cut, n))

    x, y = array("I"), array("I")
    dot = weighted = gap = 0
    # Each index gets at least the sum of all odd request numbers,
    # and one extra unit per split at or before its block.
    weight = rounds**2
    for block, extra in enumerate(offsets):
        weight += extra
        roles = list(range(16))
        rng.shuffle(roles)
        for role in roles:
            a, b = rng.getrandbits(32), rng.getrandbits(32)
            lo, hi = sorted((a, b if a != b else b ^ 1))
            if not block and role in (0, 14, 15):
                lo, hi = int(role == 0), (1 << 32) - 1
            if role == 15:
                lo = hi
            dot += weight * lo * hi
            if role < active:
                weighted += weight * (hi - lo) * lo
                gap += weight * (hi - lo)
                x.append(hi)
                y.append(lo)
            else:
                x.append(lo)
                y.append(hi)

    words = array("I", [n, 2 * rounds]) + x + y + queries
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), dict(dot=dot, branch=weighted, mask=weighted, gap=gap)


def generate(n, active, mode):
    require((n, active, mode) in SAMPLES, "unknown product sample")
    body, answers = vectors(n, active)
    return pack("<I", MODES.index(mode)) + body, f"{answers[mode] % (1 << 64)}\n".encode()


def command(build):
    compiler, setting = build.split("-")
    flags = []
    if setting == "off":
        flags = (["-fno-tree-loop-vectorize", "-fno-tree-slp-vectorize"] if compiler == "gcc"
                 else ["-fno-vectorize", "-fno-slp-vectorize"])
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra",
            "-Werror", *flags, "products.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{active}/{mode}", *generate(n, active, mode)) for n, active, mode in SAMPLES)
    return trial.prepare(root, ("products.cpp",), COMMANDS, samples, visits=VISITS, seed=SEED)


def labels():
    for build in BUILDS:
        for n, active, mode in SAMPLES:
            yield f"{build}/{n}/{active}/{mode}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def settings(compilers=COMPILERS, modes=MODES):
        pairs = ((f"{c}-auto/{n}/{k}/{m}", f"{c}-off/{n}/{k}/{m}")
                 for c, n, k, m in product(compilers, SIZES, ACTIVE, modes))
        return trial.contrasts(timings, pairs, choices=True)

    def mask_over(mode):
        pairs = ((f"{b}/{n}/{k}/{mode}", f"{b}/{n}/{k}/mask") for b, n, k in product(BUILDS, SIZES, ACTIVE))
        return trial.contrasts(timings, pairs)

    def density(modes):
        pairs = ((f"{b}/{n}/1/{m}", f"{b}/{n}/8/{m}") for b, n, m in product(BUILDS, SIZES, modes))
        return trial.contrasts(timings, pairs)

    return dict(methods=settings(), by_compiler={c: settings([c]) for c in COMPILERS},
                by_mode={m: settings(modes=[m]) for m in MODES},
                by_compiler_mode={f"{c}-{m}": settings([c], [m]) for c, m in product(COMPILERS, MODES)},
                forms=mask_over("branch"), multiply=mask_over("gap"), selection=mask_over("dot"),
                densities=density(MODES), density_by_mode={m: density([m]) for m in MODES})


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.COMBINED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
