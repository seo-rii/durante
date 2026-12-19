"""Measure direct and FFT convolution across a one-sample padding boundary."""
from itertools import pairwise, product
from random import Random
from struct import pack, unpack

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xEC402ED1
SIZES = (16384, 32768, 65536)
LENGTHS = (128, 608)
LAYOUTS = ("before", "after")
COMPILERS = ("gcc", "clang")
METHODS = ("direct", "fft")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LENGTHS, LAYOUTS))
INPUTS = model.HERE / "echo-inputs.json.gz"
ARCHIVE = model.HERE / "echo.json.gz"
REGISTRATION = "47f859c5f36264744725306a43a5353e03889d3aea9432630941a8916e48dcee"
PIN = "2db2925c78c1750620dc6439377fdfbc83675df15a7c7b52f5614808c5979ea8"


def coefficients(signal, taps):
    """Evaluate the two polynomials at 2**32 and multiply as signed integers."""
    def polynomial(values):
        # Remove the bias after packing, allowing a negative integer result.
        raw = pack(f"<{len(values)}I", *(x + 31 for x in values))
        return int.from_bytes(raw, "little") - int.from_bytes(pack("<I", 31) * len(values), "little")

    length = len(signal) + len(taps) - 1
    result = polynomial(signal) * polynomial(taps)
    # Every coefficient is in [-584288, 584288]. Shift all into [0, 2**32)
    # before unpacking so negative values cannot borrow from adjacent words.
    bias = 1 << 31
    result += int.from_bytes(pack("<I", bias) * length, "little")
    return [x - bias for x in unpack(f"<{length}I", result.to_bytes(4 * length, "little"))]


def answer(signal, taps):
    checksum = 14695981039346656037
    for x in coefficients(signal, taps):
        checksum = ((checksum ^ x) * 1099511628211) & ((1 << 64) - 1)
    return f"{checksum}\n".encode()


def generate(size, m, layout):
    require((size, m, layout) in SAMPLES, "unknown echo sample")
    n = size + 1 - max(LENGTHS) + (layout == "after")
    samples, filters = Random(SEED), Random(SEED ^ 1)
    signal = [samples.randint(-31, 31) for _ in range(n)]
    taps = [filters.randint(-31, 31) for _ in range(m)]
    data = f"{n} {m}\n" + " ".join(map(str, signal)) + "\n" + " ".join(map(str, taps)) + "\n"
    return data.encode("ascii"), answer(signal, taps)


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DUSE_FFT"] if method == "fft" else []), "echo.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{m}/{s}", *generate(n, m, s)) for n, m, s in SAMPLES)
    return trial.prepare(root, ("echo.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, m, layout in SAMPLES:
            yield f"{build}/{n}/{m}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-direct/{n}/{m}/{s}", f"{c}-fft/{n}/{m}/{s}")
                 for c in compilers for n, m, s in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    layouts = ((f"{b}/{n}/{m}/before", f"{b}/{n}/{m}/after")
               for b, n, m in product(BUILDS, SIZES, LENGTHS))
    lengths = ((f"{b}/{n}/{m}/{s}", f"{b}/{n}/{k}/{s}")
               for b, n, (m, k), s in product(BUILDS, SIZES, pairwise(LENGTHS), LAYOUTS))
    sizes = ((f"{b}/{n}/{m}/{s}", f"{b}/{k}/{m}/{s}")
             for b, (n, k), m, s in product(BUILDS, pairwise(SIZES), LENGTHS, LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=trial.contrasts(timings, layouts), lengths=trial.contrasts(timings, lengths),
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BALANCED),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
