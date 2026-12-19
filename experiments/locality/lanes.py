"""Compare route-by-route and departure-order gate scheduling."""
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x5A7F1135
STAGES = 8
SIZES = (8192, 131072, 2097152)
WIDTHS = {"single": 1, "parallel": 1024}
ORDERS = tuple(WIDTHS)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("route", "sweep")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "lanes-inputs.json.gz"
ARCHIVE = model.HERE / "lanes.json.gz"
REGISTRATION = "f47d3bbb38d77a134051e2534837e25d79fc0b03d68091d6ac148a729be6081f"
PIN = "2e30c9cde44e434c2b68e44b63276f47917f998c1bf8ffd62d1f8b242c4b041e"


def delays(n, width, stages, seed):
    """Compose gate constraints backwards and sum the delays on each route exactly."""
    require(all(type(x) is int for x in (n, width, stages, seed)) and 1 <= n <= 2097152
            and 1 <= width <= 1024 and n % width == 0 and 0 <= stages <= 8
            and 0 <= seed < 2**32, "invalid lane parameters")
    routes = [[] for _ in range(width)]
    for _ in range(stages):
        for gates in routes:
            seed = (1664525 * seed + 1013904223) % 2**32
            travel = seed >> 24
            seed = (1664525 * seed + 1013904223) % 2**32
            gates.append((travel, (seed * n) >> 32))

    count = n // width
    total = weighted = 0
    for lane, gates in enumerate(routes):
        distance = floor = 0
        for travel, opening in reversed(gates):
            floor = max(floor, opening + distance)
            distance += travel

        # Arrival of trip i is max(i + distance, floor). Waiting above
        # the travel time decreases by width at each successive departure.
        gap = floor - distance - lane
        waiting = min(count, max(0, (gap + width - 1) // width))
        linear = waiting * (waiting - 1) // 2
        squares = waiting * (waiting - 1) * (2 * waiting - 1) // 6
        extra = gap * waiting - width * linear
        weights = count * (lane + 1) + width * count * (count - 1) // 2
        total += distance * count + extra
        weighted += distance * weights + (lane + 1) * extra + width * (gap * linear - width * squares)
    return total, weighted


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown lane sample")
    width = WIDTHS[order]
    raw = f"{n} {width} {STAGES} {SEED}\n"
    total, weighted = delays(n, width, STAGES, SEED)
    return raw.encode("ascii"), f"{total} {weighted}\n".encode("ascii")


COMMANDS = trial.solver_commands("lanes", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("lanes.cpp", "lanes.rs"), COMMANDS, samples, widths=WIDTHS, stages=STAGES, seed=SEED)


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
