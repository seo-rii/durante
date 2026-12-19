"""Count distinct binary prefixes by inserting keys or inspecting adjacent sorted keys."""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x1946BF23
SIZES = (1024, 16384, 262144)
WIDTHS = {"narrow": 12, "wide": 32}
ORDERS = tuple(WIDTHS)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("trie", "sorted")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "prefixes-inputs.json.gz"
ARCHIVE = model.HERE / "prefixes.json.gz"
REGISTRATION = "b309ae0b2b06420e157f2690362b5ab2f37eebbfb4bb92ab2ee3c3f39da5d07f"
PIN = "8c0e080fde5765250813ce72ab1eba9a415ce7f4aecb38e64d3029494626dd5b"


@lru_cache(maxsize=len(SAMPLES), typed=True)
def count(n, width, seed):
    """Deduplicate the keys, then drop the last bit at each depth."""
    require(all(type(x) is int for x in (n, width, seed)) and 0 <= n <= 262144
            and 1 <= width <= 32 and 0 <= seed < 2**32, "invalid prefix parameters")
    words = set()
    for _ in range(n):
        seed = (1664525 * seed + 1013904223) % 2**32
        words.add(seed >> (32 - width))
    result = 0
    for _ in range(32):
        result += len(words)
        words = {word >> 1 for word in words}
    return result


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown prefix sample")
    width = WIDTHS[order]
    return f"{n} {width} {SEED}\n".encode("ascii"), f"{count(n, width, SEED)}\n".encode("ascii")


COMMANDS = trial.solver_commands("prefixes", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("prefixes.cpp", "prefixes.rs"), COMMANDS, samples, widths=WIDTHS, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BRANCHES),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
