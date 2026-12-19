"""Compare prefix and streaming square sums on a grid and its transpose."""
from itertools import pairwise, product
from random import Random
from struct import pack, unpack

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x71E58C03
SIZES = (256, 512, 1024)
LENGTHS = (8, 64)
LAYOUTS = ("wide", "tall")
COMPILERS = ("gcc", "clang")
METHODS = ("prefix", "rolling")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LENGTHS, LAYOUTS))
INPUTS = model.HERE / "tiles-inputs.json.gz"
ARCHIVE = model.HERE / "tiles.json.gz"
REGISTRATION = "c185829cc0419bc004692d870d2bffad95ca3011eccd797196ae218582bf9340"
PIN = "0855ad43b45a40247b323f931b7e0b57ab8533618e072b80598323c3bbb1b1de"


def answer(rows, k):
    """Convolve packed rows with k ones. Every coefficient fits in 16 bits."""
    width = len(rows[0])
    require(1 <= k <= min(64, len(rows), width), "invalid square size")
    packed = [int.from_bytes(pack(f"<{width}H", *(x - 48 for x in row)), "little") for row in rows]
    mask = ((1 << (16 * k)) - 1) // 65535
    best = 0
    for i in range(len(rows) - k + 1):
        product_row = sum(packed[i:i+k]) * mask
        sums = unpack(f"<{width + k - 1}H", product_row.to_bytes(2 * (width + k - 1), "little"))
        best = max(best, max(sums[k-1:width]))
    return f"{best}\n".encode("ascii")


def generate(n, k, layout):
    require((n, k, layout) in SAMPLES, "unknown tiles sample")
    rows = [bytes(Random(SEED + i).choices(b"0123456789", k=n * 4)) for i in range(n // 4)]
    if layout == "tall":
        rows = [bytes(column) for column in zip(*rows)]
    header = f"{len(rows)} {len(rows[0])} {k}\n".encode("ascii")
    return header + b"\n".join(rows) + b"\n", answer(rows, k)


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DROLLING"] if method == "rolling" else []), "tiles.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{k}/{layout}", *generate(n, k, layout)) for n, k, layout in SAMPLES)
    return trial.prepare(root, ("tiles.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, k, layout in SAMPLES:
            yield f"{build}/{n}/{k}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-prefix/{n}/{k}/{s}", f"{c}-rolling/{n}/{k}/{s}")
                 for c in compilers for n, k, s in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    layouts = ((f"{b}/{n}/{k}/wide", f"{b}/{n}/{k}/tall") for b, n, k in product(BUILDS, SIZES, LENGTHS))
    lengths = ((f"{b}/{n}/{k}/{s}", f"{b}/{n}/{m}/{s}")
               for b, n, (k, m), s in product(BUILDS, SIZES, pairwise(LENGTHS), LAYOUTS))
    sizes = ((f"{b}/{n}/{k}/{s}", f"{b}/{m}/{k}/{s}")
             for b, (n, m), k, s in product(BUILDS, pairwise(SIZES), LENGTHS, LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=trial.contrasts(timings, layouts), lengths=trial.contrasts(timings, lengths),
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.PHASE),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
