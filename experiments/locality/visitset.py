"""Count distinct visits with a word per vertex or one bit per vertex."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xCD30A4D5
SIZES = (65536, 524288)
RANGES = (4096, 262144, 16777216)
SAMPLES = tuple(product(SIZES, RANGES))
COMPILERS = ("gcc", "rust")
METHODS = ("word", "packed")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "visitset-inputs.json.gz"
ARCHIVE = model.HERE / "visitset.json.gz"
REGISTRATION = "28c7b9498d3f87c7b78a2419659135bbaf391ace95070d272ed8d1d40da0292d"
PIN = "7c6a9f5c19d2d45dcd90b295e751f34726a71e10dff3d1861166f65425c7a490"


def vertices(n, k, state):
    for _ in range(n):
        state ^= (state << 13) & 0xFFFFFFFF
        state ^= state >> 17
        state ^= (state << 5) & 0xFFFFFFFF
        yield state % k


def distinct(n, k, seed):
    """Keep the observed identifiers in a set, independent of either bitmap layout."""
    require(type(n) is int and 1 <= n <= 524288 and type(k) is int and 1 <= k <= 16777216
            and k.bit_count() == 1 and type(seed) is int and 1 <= seed < 2**32, "invalid visit parameters")
    return len(set(vertices(n, k, seed)))


def generate(n, k):
    require((n, k) in SAMPLES, "unknown visit sample")
    return f"{n} {k} {SEED}\n".encode("ascii"), f"{distinct(n, k, SEED)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "packed"] if method == "packed" else []), "visitset.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DPACKED"] if method == "packed" else []), "visitset.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{k}", *generate(n, k)) for n, k in SAMPLES)
    return trial.prepare(root, ("visitset.cpp", "visitset.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build, n, k in product(BUILDS, SIZES, RANGES):
        yield f"{build}/{n}/{k}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-word/{n}/{k}", f"{c}-packed/{n}/{k}") for c, n, k in product(compilers, SIZES, RANGES))
        return trial.contrasts(timings, pairs, choices=True)

    ranges = ((f"{b}/{n}/{k}", f"{b}/{n}/{r}") for b, n, (k, r) in product(BUILDS, SIZES, pairwise(RANGES)))
    sizes = ((f"{b}/{n}/{k}", f"{b}/{m}/{k}") for b, (n, m), k in product(BUILDS, pairwise(SIZES), RANGES))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                ranges=trial.contrasts(timings, ranges), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.TRAFFIC),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
