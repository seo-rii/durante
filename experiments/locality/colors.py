"""Compare a color histogram with a sorted merge on two equally spaced palettes."""
from collections import Counter
from itertools import product
from math import comb

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xC01A2026
PALETTE = 4096
SIZES = (4096, 32768, 262144)
SPACING = {"dense": 1, "dispersed": 1024}
ORDERS = tuple(SPACING)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("histogram", "merge")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "colors-inputs.json.gz"
ARCHIVE = model.HERE / "colors.json.gz"
REGISTRATION = "a1d3d37bc6d9fc9669f392bb01869ee2e54cbfdd2a9d17841f25f2cc6dabb82e"
PIN = "ba6f09ade270c9eeaeca1dedb038bacd5d427c92edc7f273ce05aac9aea62eec"


def matches(n, k, spacing, seed):
    """Subtract pairs within each list from all equal pairs on the unscaled ranks."""
    require(all(type(x) is int for x in (n, k, spacing, seed)) and 1 <= n <= 262144
            and 1 <= k <= 4096 and 1 <= spacing <= 1024 and 0 <= seed < 2**32,
            "invalid color parameters")

    def ranks():
        nonlocal seed
        for _ in range(n):
            seed = (1664525 * seed + 1013904223) % 2**32
            yield seed * k // 2**32

    def pairs(counts):
        return sum(comb(count, 2) for count in counts.values())

    left, right = Counter(ranks()), Counter(ranks())
    return pairs(left + right) - pairs(left) - pairs(right)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown color sample")
    spacing = SPACING[order]
    answer = matches(n, PALETTE, spacing, SEED)
    return f"{n} {PALETTE} {spacing} {SEED}\n".encode("ascii"), f"{answer}\n".encode("ascii")


COMMANDS = trial.solver_commands("colors", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("colors.cpp", "colors.rs"), COMMANDS, samples,
                         palette=PALETTE, spacing=SPACING, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.WRITEBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
