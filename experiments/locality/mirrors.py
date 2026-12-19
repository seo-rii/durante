"""Count all palindromic substrings by expansion and Manacher's algorithm."""
from functools import lru_cache
from itertools import product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


RUN = 128
SEED = 0xB7E15162
SIZES = (2048, 32768, 262144)
ORDERS = ("shuffled", "runs")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("expand", "manacher")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "mirrors-inputs.json.gz"
ARCHIVE = model.HERE / "mirrors.json.gz"
REGISTRATION = "fa8006743b3dd2f43f1543460e31cf539d8eab8bdf699545da6fea9fe327ecd6"
PIN = "8cb307f5705ce345935a07ab080888b2d1e99a0299b984768bc763377f99dd4d"


def count(text):
    """Count palindromic suffixes of each prefix with a palindromic tree."""
    require(isinstance(text, bytes) and 1 <= len(text) <= 262144 and text.isalpha() and text.islower(),
            "expected a nonempty lowercase ASCII string of at most 262144 bytes")
    # The root of length -1 always accepts the current byte as a singleton.
    length = [-1, 0]
    link = [0, 0]
    suffixes = [0, 0]
    edges = {}

    def extendable(node, end):
        while True:
            left = end - length[node] - 1
            if left >= 0 and text[left] == text[end]:
                return node
            node = link[node]

    last = 1
    total = 0
    for end, letter in enumerate(text):
        parent = extendable(last, end)
        if (parent, letter) not in edges:
            size = length[parent] + 2
            suffix = 1 if size == 1 else edges[extendable(link[parent], end), letter]
            edges[parent, letter] = len(length)
            length.append(size)
            link.append(suffix)
            suffixes.append(suffixes[suffix] + 1)
        last = edges[parent, letter]
        total += suffixes[last]
    return total


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown mirrors sample")
    rng = Random(SEED)
    block = b"".join(bytes([ch]) * RUN for ch in b"abcd")
    text = bytearray()
    for _ in range(n // len(block)):
        part = bytearray(block)
        if order == "shuffled":
            rng.shuffle(part)
        text.extend(part)
    word = bytes(text)
    return word + b"\n", f"{count(word)}\n".encode("ascii")


COMMANDS = trial.solver_commands("mirrors", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("mirrors.cpp", "mirrors.rs"), COMMANDS, samples, run=RUN, seed=SEED)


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
