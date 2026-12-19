"""Compare library comparison sorts and stable byte passes on the same unsigned keys."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xADF39145C3C171AB
SIZES = (4096, 16384, 65536, 262144, 1048576)
SAMPLES = tuple((n,) for n in SIZES)
COMPILERS = ("gcc", "rust")
METHODS = ("comparison", "byte")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "radix-inputs.json.gz"
ARCHIVE = model.HERE / "radix.json.gz"
REGISTRATION = "9067e5456fead1b4b5c48938726691a2ae43cf9712bc8851606a27cf465f698a"
PIN = "c164f5c68b5b5b8b4db7c9883786288cf1f5a5f7fc9a4df05a25c66d59f245e5"


def keys(n, state):
    for _ in range(n):
        state = (6364136223846793005 * state + 1442695040888963407) % 2**64
        yield state // 2**32


def checksum(n, seed):
    """Use Python's sort and accumulate in unbounded integers before reducing."""
    require(type(n) is int and 1 <= n <= 1048576 and type(seed) is int and 0 <= seed < 2**64,
            "invalid sorting parameters")
    return sum(i * key for i, key in enumerate(sorted(keys(n, seed)), 1)) % 2**64


def generate(n):
    require(type(n) is int and n in SIZES, "unknown sorting sample")
    return f"{n} {SEED}\n".encode("ascii"), f"{checksum(n, SEED)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "byte"] if method == "byte" else []), "radix.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DBYTE"] if method == "byte" else []), "radix.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("radix.cpp", "radix.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-comparison/{n}", f"{c}-byte/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{build}/{n}", f"{build}/{m}") for build, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FOOTPRINT),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
