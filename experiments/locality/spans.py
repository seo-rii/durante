"""Compare difference arrays and sorted events on scaled intervals."""
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 2718281828
SIZES = (2048, 16384, 131072)
SCALES = {"dense": 1, "sparse": 64}
ORDERS = tuple(SCALES)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("diff", "sweep")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "spans-inputs.json.gz"
ARCHIVE = model.HERE / "spans.json.gz"
REGISTRATION = "37c53248914c528ccfb6fdae1099b89e637366fa2e4ead4682043f03cfa493ff"
PIN = "31c6e6ec58dd3604eadb1b26a046f0d1df28a2893512bd9c6eded123620569ff"


def coverage(n, scale, state):
    """Paint the short intervals before dilation, saturating each cell at two."""
    require(all(type(x) is int for x in (n, scale, state)) and 1 <= n <= 131072
            and 1 <= scale <= 64 and 0 <= state < 2**32, "invalid span parameters")
    cells = bytearray(n)
    for _ in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        left = state * n // 2**32
        state = (1664525 * state + 1013904223) % 2**32
        width = 1 + state // 2**30
        for x in range(left, min(left + width, n)):
            if cells[x] < 2:
                cells[x] += 1
    return scale * (n - cells.count(0)), scale * cells.count(2)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown spans sample")
    scale = SCALES[order]
    raw = f"{n} {scale} {SEED}\n"
    covered, doubled = coverage(n, scale, SEED)
    return raw.encode("ascii"), f"{covered} {doubled}\n".encode("ascii")


COMMANDS = trial.solver_commands("spans", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("spans.cpp", "spans.rs"), COMMANDS, samples, scales=SCALES, seed=SEED)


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
