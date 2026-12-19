"""Compare full sorting and selection for the lower median with and without ties."""
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x51EC2026
SIZES = (8192, 65536, 524288)
WIDTHS = {"distinct": 32, "repeated": 4}
ORDERS = tuple(WIDTHS)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("sort", "select")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "midrank-inputs.json.gz"
ARCHIVE = model.HERE / "midrank.json.gz"
REGISTRATION = "83aec4b492eb66bc1f3169848933515e1d653adfad63f4a96dd236603a88d119"
PIN = "fbc4c0165c1d506579d2a4d8ac40dd2a69815746c52634854b429406ebc18cc4"


def lower_median(n, width, seed):
    """Find the full-width rank by two histograms. Truncation preserves rank order."""
    require(all(type(x) is int for x in (n, width, seed)) and 1 <= n <= 524288
            and 1 <= width <= 32 and 0 <= seed < 2**32, "invalid median parameters")

    def values():
        state = seed
        for _ in range(n):
            state = (1664525 * state + 1013904223) % 2**32
            yield state

    def locate(counts, rank):
        for bucket, count in enumerate(counts):
            if rank < count:
                return bucket, rank
            rank -= count
        raise AssertionError("missing median")

    high = [0] * 65536
    for value in values():
        high[value >> 16] += 1
    prefix, rank = locate(high, (n - 1) // 2)

    low = [0] * 65536
    for value in values():
        if value >> 16 == prefix:
            low[value & 65535] += 1
    suffix, _ = locate(low, rank)
    return ((prefix << 16) | suffix) >> (32 - width)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown median sample")
    width = WIDTHS[order]
    answer = lower_median(n, width, SEED)
    return f"{n} {width} {SEED}\n".encode("ascii"), f"{answer}\n".encode("ascii")


COMMANDS = trial.solver_commands("midrank", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("midrank.cpp", "midrank.rs"), COMMANDS, samples,
                         widths=WIDTHS, seed=SEED)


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
