"""Compare processing a sensor series at a time with updating all channels at each step."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SIZES = (262_144, 1_048_576, 3_145_728)
CHANNELS = (4, 32)
WINDOWS = (8, 32)
SEED = 0x561234AB
COMPILERS = ("gcc", "clang")
METHODS = ("series", "batched")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, CHANNELS, WINDOWS))
INPUTS = model.HERE / "sensors-inputs.json.gz"
ARCHIVE = model.HERE / "sensors.json.gz"
REGISTRATION = "ddb0c5f515665f8319c4f5fbdb97561dcd48b3772da734727fe095aa6b8a15ef"
PIN = "e24bb342e36078b62d5c38c0b25e716d9d4f25d12c76e63aab6e28b15690aa49"


def total_peaks(n, channels, window, seed):
    """Compute each final numerator as a weighted integer sum of readings."""
    require(1 <= n <= 3_145_728 and 1 <= channels <= 32 and 1 <= window <= 32
            and n % (channels * window) == 0 and 0 <= seed < 2**32, "invalid sensor frame")
    total = 0
    for _ in range(n // (channels * window)):
        levels = [0] * channels
        for t in range(window):
            for c in range(channels):
                levels[c] += ((seed >> 20) & 4095) << t
                seed += 2_654_435_769
        total += max(levels)
    return total


def generate(n, channels, window):
    require((n, channels, window) in SAMPLES, "unknown sensor sample")
    args = n, channels, window, SEED
    wire = " ".join(map(str, args)) + "\n"
    return wire.encode("ascii"), f"{total_peaks(*args)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DBATCHED"] if method == "batched" else []), "sensors.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = (("/".join(map(str, args)), *generate(*args)) for args in SAMPLES)
    return trial.prepare(root, ("sensors.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, channels, window in SAMPLES:
            yield f"{build}/{n}/{channels}/{window}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-series/{n}/{k}/{w}", f"{c}-batched/{n}/{k}/{w}")
                 for c in compilers for n, k, w in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    channels = ((f"{b}/{n}/4/{w}", f"{b}/{n}/32/{w}") for b, n, w in product(BUILDS, SIZES, WINDOWS))
    windows = ((f"{b}/{n}/{k}/8", f"{b}/{n}/{k}/32") for b, n, k in product(BUILDS, SIZES, CHANNELS))
    sizes = ((f"{b}/{n}/{k}/{w}", f"{b}/{m}/{k}/{w}")
             for b, (n, m), k, w in product(BUILDS, pairwise(SIZES), CHANNELS, WINDOWS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                channels=trial.contrasts(timings, channels), windows=trial.contrasts(timings, windows),
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FEEDBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
