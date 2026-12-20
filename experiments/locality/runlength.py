"""Compare scalar and eight-byte run detection on clustered and noisy streams."""
from itertools import groupby, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 27012026
SIZES = (4096, 65536, 1048576)
RATES = {"clustered": 512, "noisy": 65536}
ORDERS = tuple(RATES)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("scalar", "word")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "runlength-inputs.json.gz"
ARCHIVE = model.HERE / "runlength.json.gz"
REGISTRATION = "ec1055324f944ace54aa0a7d1848fc1544be85bd081bf6fd413d66b97d1da413"
PIN = "8d75fb82f38d2afa555f897f0ca40e2747cda6efb99675f349604a93ef1a5b9c"


def encoded(n, rate, state):
    """Count one byte per symbol plus unsigned base-128 lengths. Sum exclusive run ends."""
    require(all(type(x) is int for x in (n, rate, state)) and 1 <= n <= 1048576
            and 0 <= rate <= 65536 and 0 <= state < 2**32, "invalid run parameters")

    def values():
        value = 0
        x = state
        for _ in range(n):
            x = (1664525 * x + 1013904223) % 2**32
            if x >> 16 < rate:
                value = (x >> 8) & 255
            yield value

    size = end = checksum = 0
    for _, group in groupby(values()):
        length = sum(1 for _ in group)
        size += 1 + (length.bit_length() + 6) // 7
        end += length
        checksum += end
    return size, checksum


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown run sample")
    rate = RATES[order]
    size, checksum = encoded(n, rate, SEED)
    return f"{n} {rate} {SEED}\n".encode("ascii"), f"{size} {checksum}\n".encode("ascii")


COMMANDS = trial.solver_commands("runlength", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("runlength.cpp", "runlength.rs"), COMMANDS, samples,
                         rates=RATES, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
