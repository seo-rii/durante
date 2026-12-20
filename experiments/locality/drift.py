"""Sum the distance of the robot that moved on each tick.

Read the tick count, number of robots, visit order (local or random)
and unsigned 64-bit seed. Robots start at the origin. Advance SplitMix64
once per tick. The high 20 bits modulo the robot count select a robot.
In local order, each group of 64 ticks retains the first selection's
block of 64 robots and uses each new selection's offset in the block.

The two low bytes each encode one displacement as the low nibble
minus the high nibble, x first. Add the selected robot's Manhattan
distance after moving. At tick t both distances and absolute diagonal
coordinates are at most 30t < 2**25. The total is at most 15n(n+1) < 2**44.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 786_432
SEED = 0xCDF7C0936A149E25
SIZES = (1024, 16384, 131072, 1048576)
ORDERS = ("local", "random")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("cartesian", "diagonal")
COMMANDS = trial.solver_commands("drift", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "drift-inputs.json.gz"
ARCHIVE = model.HERE / "drift.json.gz"
REGISTRATION = "8a995378685887c87a2118f6b1c7844c3991cde285016a7c3a4f9673472edf93"
PIN = None


def moves(n, robots, order, state):
    mask = 2**64 - 1
    for tick in range(n):
        state = (state + 0x9E3779B97F4A7C15) & mask
        word = ((state ^ (state >> 30)) * 0xBF58476D1CE4E5B9) & mask
        word = ((word ^ (word >> 27)) * 0x94D049BB133111EB) & mask
        word ^= word >> 31
        robot = (word >> 44) % robots
        if order == "local":
            if tick % 64 == 0:
                block = robot // 64
            robot = block * 64 + robot % 64
        dx = (word & 15) - ((word >> 4) & 15)
        dy = ((word >> 8) & 15) - ((word >> 12) & 15)
        yield robot, dx, dy


def solve(n, robots, order, seed):
    require(all(type(x) is int for x in (n, robots, seed)) and 1 <= n <= N
            and 64 <= robots <= SIZES[-1] and robots.bit_count() == 1
            and order in ORDERS and 0 <= seed < 2**64, "invalid robot parameters")
    x, y = array("i", [0]) * robots, array("i", [0]) * robots
    total = 0
    for robot, dx, dy in moves(n, robots, order, seed):
        x[robot] += dx
        y[robot] += dy
        total += abs(x[robot]) + abs(y[robot])
    return total


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(robots, order):
    require(type(robots) is int and (robots, order) in SAMPLES, "unknown robot sample")
    total = solve(N, robots, order, SEED)
    return f"{N} {robots} {order} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{r}/{o}", *generate(r, o)) for r, o in SAMPLES)
    return trial.prepare(root, ("drift.cpp", "drift.rs"), COMMANDS, samples,
                         count=N, seed=SEED, cluster=64)


def labels():
    for build, robots, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{robots}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
