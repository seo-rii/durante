"""Maximum simultaneous cargo weight with short and long booking windows."""
from itertools import accumulate, pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xAC593B20
SIZES = (4096, 16384, 49152)
LAYOUTS = ("ordered", "mixed")
OVERLAPS = {"short": 8, "long": 8192}
COMPILERS = ("gcc", "rust")
METHODS = ("heap", "sweep")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LAYOUTS, OVERLAPS))
INPUTS = model.HERE / "cargoes-inputs.json.gz"
ARCHIVE = model.HERE / "cargoes.json.gz"
REGISTRATION = "539a6cdc19d0e62b8dc9d22ce699bccac7edaf66a8315cc4f498252c8e5322ca"
PIN = "714dc5dc8be9d55418cea2c87e685075938af91a342302c326c84e75eb166748"


def bookings(n, seed, span, mixed):
    require(1 <= n <= 65536 and 0 <= seed < 2**32 and 1 <= span <= 8192 and mixed in (0, 1),
            "invalid booking parameters")
    rows = []
    state = seed
    for i in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        high, low = divmod(state, 2**19)
        start = i // 4
        rows.append((start, start + 1 + high % span, 2**19 + low))
    if mixed:
        for i in range(n - 1, 0, -1):
            state = (1664525 * state + 1013904223) % 2**32
            j = state % (i + 1)
            rows[i], rows[j] = rows[j], rows[i]
    return rows


def peak(rows):
    """Sum all changes at a tick before reading its load."""
    changes = [0] * (1 + max(stop for _, stop, _ in rows))
    for start, stop, weight in rows:
        changes[start] += weight
        changes[stop] -= weight
    return max(accumulate(changes))


def generate(n, layout, overlap):
    require((n, layout, overlap) in SAMPLES, "unknown cargo sample")
    args = n, SEED, OVERLAPS[overlap], LAYOUTS.index(layout)
    wire = " ".join(map(str, args)) + "\n"
    return wire.encode("ascii"), f"{peak(bookings(*args))}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "sweep"] if method == "sweep" else []), "cargoes.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DSWEEP"] if method == "sweep" else []), "cargoes.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = (("/".join(map(str, args)), *generate(*args)) for args in SAMPLES)
    return trial.prepare(root, ("cargoes.cpp", "cargoes.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, layout, overlap in SAMPLES:
            yield f"{build}/{n}/{layout}/{overlap}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-heap/{n}/{l}/{o}", f"{c}-sweep/{n}/{l}/{o}")
                 for c in compilers for n, l, o in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    layouts = ((f"{b}/{n}/ordered/{o}", f"{b}/{n}/mixed/{o}")
               for b, n, o in product(BUILDS, SIZES, OVERLAPS))
    overlaps = ((f"{b}/{n}/{l}/short", f"{b}/{n}/{l}/long")
                for b, n, l in product(BUILDS, SIZES, LAYOUTS))
    sizes = ((f"{b}/{n}/{l}/{o}", f"{b}/{m}/{l}/{o}")
             for b, (n, m), l, o in product(BUILDS, pairwise(SIZES), LAYOUTS, OVERLAPS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=trial.contrasts(timings, layouts), overlaps=trial.contrasts(timings, overlaps),
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FEEDBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
