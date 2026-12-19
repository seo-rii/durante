"""Vary window width and order on the same distinct values for the existing C++ median solvers."""
from functools import lru_cache
from random import Random

from . import device_cpp


N = 192_000
SIZES = {"window": (63, 511, 4095, 32767)}
ALGORITHMS = {"window": device_cpp.ALGORITHMS["median"]}
oracle = device_cpp.oracle


def controls():
    """Check both orders on eight values, from singleton windows to a single full window."""
    for width in range(1, 9):
        for variant in (0, 1):
            yield "window", width, variant, 73


@lru_cache(maxsize=4)
def _values(count, variant, seed):
    values = Random(seed).sample(range(10_000_000, 100_000_000), count)
    if variant:
        values.sort()
    return (" ".join(map(str, values)) + "\n").encode("ascii")


def make(task: str, n: int, variant: int, seed: int) -> bytes:
    """The size coordinate n is the window width. The number of values stays fixed."""
    if task != "window" or type(n) is not int or not (1 <= n <= 8 or n in SIZES["window"]):
        raise ValueError("invalid task or window width")
    if type(variant) is not int or variant not in (0, 1):
        raise ValueError("invalid variant")
    if type(seed) is not int or not 1 <= seed < 2**32:
        raise ValueError("invalid seed")
    count = 8 if n <= 8 else N
    return f"median {count} {n:05d}\n".encode("ascii") + _values(count, variant, seed)
