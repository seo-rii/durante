"""Count overlapping matches with KMP and the Z algorithm under different mismatch patterns."""
from itertools import pairwise, product
from random import Random
import re

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x0B41D36F
SIZES = (262144, 1048576, 2097152)
LENGTHS = (16, 2048)
SHAPES = ("dense", "near", "clustered", "scrambled")
COMPILERS = ("gcc", "clang")
METHODS = ("kmp", "z")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LENGTHS, SHAPES))
INPUTS = model.HERE / "border-inputs.json.gz"
ARCHIVE = model.HERE / "border.json.gz"
REGISTRATION = "abbf86dd74828dc26a2a374b67fa13cf0fd86d2f0410952504023950b3247c47"
PIN = "fb6d30bd614ebb19ae73665035e7baa5be618b2a5584a3d9bc2c962e6c1dea5d"


def answer(text, m):
    """Collapse disjoint ab tokens and count all windows in each long run."""
    tokens = text.replace(b"ab", b"*")
    need = m // 2
    runs = re.finditer(rb"\*{%d,}" % need, tokens)
    count = sum(r.end() - r.start() - need + 1 for r in runs)
    return f"{count}\n".encode()


def generate(n, m, shape):
    require((n, m, shape) in SAMPLES, "unknown border sample")
    pattern = b"ab" * (m // 2)
    data = bytearray(b"ab" * (n // 2))
    if shape == "clustered":
        data[n - 2 * (n // m) + 1::2] = b"c" * (n // m)
    if shape == "scrambled":
        # Independently swap each pair, keeping each block's final ac intact.
        flips = bytearray(Random(SEED).randbytes(n // 2))
        flips[m // 2 - 1::m // 2] = bytes(n // m)
        data[::2] = flips.translate(b"ab" * 128)
        data[1::2] = flips.translate(b"ba" * 128)
    if shape in ("near", "scrambled"):
        data[m - 1::m] = b"c" * (n // m)
    return pattern + b"\n" + data + b"\n", answer(data, m)


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DUSE_Z"] if method == "z" else []), "border.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{m}/{shape}", *generate(n, m, shape)) for n, m, shape in SAMPLES)
    return trial.prepare(root, ("border.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, m, shape in SAMPLES:
            yield f"{build}/{n}/{m}/{shape}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-kmp/{n}/{m}/{s}", f"{c}-z/{n}/{m}/{s}")
                 for c in compilers for n, m, s in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def shapes(first, second):
        pairs = ((f"{b}/{n}/{m}/{first}", f"{b}/{n}/{m}/{second}")
                 for b, n, m in product(BUILDS, SIZES, LENGTHS))
        return trial.contrasts(timings, pairs)

    sizes = ((f"{b}/{n}/{m}/{s}", f"{b}/{k}/{m}/{s}")
             for b, (n, k), m, s in product(BUILDS, pairwise(SIZES), LENGTHS, SHAPES))
    lengths = ((f"{b}/{n}/{m}/dense", f"{b}/{n}/{k}/dense")
               for b, n, (m, k) in product(BUILDS, SIZES, pairwise(LENGTHS)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                breaks=shapes("dense", "near"), spacing=shapes("near", "clustered"),
                shuffles=shapes("near", "scrambled"), sizes=trial.contrasts(timings, sizes),
                lengths=trial.contrasts(timings, lengths))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BALANCED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
