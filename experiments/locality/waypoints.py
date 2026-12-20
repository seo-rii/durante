"""Follow a repeating itinerary through toll roads in one district.

Intersection u has left and right destinations 109*u + 1 and 221*u + 7
modulo the district width, measured from the district's first intersection.
The toll to v is one plus (17*u + 31*v + surcharge) modulo 65521. Left
and right turns contribute surcharges of 41 and 97. Pack the final node
into the low base-n digit of the total toll.
"""
from functools import lru_cache
from itertools import cycle, islice, product

from . import walk_measure as trial
from collect import require


HOPS = {8192: 32768, 65536: 262144, 1048576: 1000000}
SIZES = tuple(HOPS)
LOCAL = 512
ITINERARY = "LRRLLRLRRRLLRRL"
ORDERS = ("local", "wide")
SAMPLES = tuple(product(SIZES, ORDERS))
COMMANDS = {
    "gcc": ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror", "waypoints.cpp"],
    "rust": ["rustc", "--edition", "2024", "-O", "-Dwarnings", "waypoints.rs"],
}
BUILDS = tuple(COMMANDS)
REGISTRATION = "ed9952124915dc38064f237dfc40b2e1a7c1f50184fb3d49b2380465b9aee6e1"


@lru_cache(maxsize=len(SAMPLES), typed=True)
def route(n, width, start, hops, itinerary):
    """Compute each road on demand and count distinct intersections departed."""
    require(all(type(v) is int for v in (n, width, start, hops))
            and 4 <= width <= n <= 1048576 and width.bit_count() == 1 and n % width == 0
            and 0 <= start < n and 0 <= hops <= 1048576
            and type(itinerary) is str and 1 <= len(itinerary) <= 64 and set(itinerary) <= {"L", "R"},
            "invalid route parameters")
    district, at = divmod(start, width)
    base = width * district
    visited = bytearray(width)
    paid = 0
    directions = {"L": (109, 1, 41), "R": (221, 7, 97)}
    for turn in islice(cycle(itinerary), hops):
        visited[at] = 1
        factor, shift, extra = directions[turn]
        nxt = (factor * at + shift) & (width - 1)
        paid += 1 + (48 * base + 17 * at + 31 * nxt + extra) % 65521
        at = nxt
    return paid * n + base + at, sum(visited)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown route sample")
    width = LOCAL if order == "local" else n
    start, hops = n // 3, HOPS[n]
    answer, _ = route(n, width, start, hops, ITINERARY)
    return f"{n} {width} {start} {hops} {ITINERARY}\n".encode("ascii"), f"{answer}\n".encode("ascii")


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("waypoints.cpp", "waypoints.rs"), COMMANDS, samples,
                         local=LOCAL, itinerary=ITINERARY)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"
