"""Twice the area of a convex hull by monotone chain or Graham scan."""
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 2718281828
SIZES = (1024, 8192, 65536)
SHAPES = {"grid": 0, "parabola": 1}
ORDERS = tuple(SHAPES)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("chain", "graham")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "hullarea-inputs.json.gz"
ARCHIVE = model.HERE / "hullarea.json.gz"
REGISTRATION = "7f1cc64ae945844fb733668d9893701c38b2d46bd2d3d9327614b3b2321eff13"
PIN = "4bd8f45442bcde1a1c21e28c420864dc14257874e9cb29106c2be021c56b7891"


def twice_area(n, shape, state):
    """Sum disjoint triangles on both sides of a diagonal using Quickhull."""
    require(all(type(x) is int for x in (n, shape, state)) and 1 <= n <= 65536
            and shape in (0, 1) and 0 <= state < 2**32, "invalid hull parameters")
    points = set()
    for _ in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        x = state >> 16
        # Both distributions repeat the same keys. On the parabola every
        # distinct point is a vertex, even on the largest input.
        points.add((x, x * x) if shape else divmod(x, 256))

    def outside(a, b, candidates):
        dx, dy = b[0] - a[0], b[1] - a[1]
        left = []
        best = 0
        for p in candidates:
            area = dx * (p[1] - a[1]) - dy * (p[0] - a[0])
            if area > 0:
                left.append(p)
                if area > best:
                    best, apex = area, p
        if not best:
            return 0
        return best + outside(a, apex, left) + outside(apex, b, left)

    first, last = min(points), max(points)
    return outside(first, last, points) + outside(last, first, points)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown hull sample")
    shape = SHAPES[order]
    answer = twice_area(n, shape, SEED)
    return f"{n} {shape} {SEED}\n".encode("ascii"), f"{answer}\n".encode("ascii")


COMMANDS = trial.solver_commands("hullarea", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("hullarea.cpp", "hullarea.rs"), COMMANDS, samples,
                         shapes=SHAPES, seed=SEED)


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
