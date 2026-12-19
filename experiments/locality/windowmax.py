"""Compare a monotonic deque with block maxima on rising and random sequences."""
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 3141592653
WIDTH = 257
SIZES = (4096, 65536, 1048576)
MASKS = {"rising": 4095, "random": 2**32 - 1}
ORDERS = tuple(MASKS)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("deque", "blocks")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "windowmax-inputs.json.gz"
ARCHIVE = model.HERE / "windowmax.json.gz"
REGISTRATION = "2474c51fce084af2aba6208fb790edfce06397290382030a362aaab63d697ac9"
PIN = "77fd1b5dc48ef628ce26f22815a5dccf82185c9d95098e073a44d9aa3c883bff"


def maxima(n, width, mask, state):
    """Rescan the current window only when its previous maximum expires."""
    require(all(type(x) is int for x in (n, width, mask, state)) and 1 <= width <= n <= 1048576
            and 0 <= mask < 2**32 and 0 <= state < 2**32, "invalid window parameters")
    values = []
    total = best = 0
    for i in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        # In the rising input the upper 20 bits encode the position.
        value = (state & mask) | ((i << 12) & ~mask)
        values.append(value)
        if value >= values[best]:
            best = i
        elif best <= i - width:
            best = max(range(i + 1 - width, i + 1), key=values.__getitem__)
        if i + 1 >= width:
            total += values[best]
    return total


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown window sample")
    mask = MASKS[order]
    answer = maxima(n, WIDTH, mask, SEED)
    return f"{n} {WIDTH} {mask} {SEED}\n".encode("ascii"), f"{answer}\n".encode("ascii")


COMMANDS = trial.solver_commands("windowmax", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("windowmax.cpp", "windowmax.rs"), COMMANDS, samples,
                         width=WIDTH, masks=MASKS, seed=SEED)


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
