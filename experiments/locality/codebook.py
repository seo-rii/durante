"""Decode a packed stream by following a binary tree or indexing a full prefix table.

A zero starts a (b - 1)-bit code and a one starts a b-bit code.
Number all short codes first, then all long codes, in increasing
order. Return the position-weighted sum of one-based symbol numbers
and the exact number of bits consumed, excluding final byte padding.
"""
from functools import lru_cache
from itertools import product
from struct import pack

from . import walk_measure as trial
from collect import require


SEED = 0x3A57D415
COUNT = 262144
SIZES = (8, 14, 19)
ORDERS = ("local", "global")
METHODS = ("tree", "table")
SAMPLES = tuple(product(SIZES, ORDERS))
COMMANDS = trial.solver_commands("codebook", METHODS)
BUILDS = tuple(COMMANDS)
REGISTRATION = "124660ae225c6caa7ace649c94a2e0f0c5cc6c28a85889d745ec3d00e798b55d"


@lru_cache(maxsize=len(SAMPLES), typed=True)
def stream(b, order, count, seed):
    """Generate the answer from symbols before packing them, independently of either decoder."""
    require(all(type(n) is int for n in (b, count, seed)) and order in ORDERS
            and 8 <= b <= 19 and 1 <= count <= 524288 and 0 < seed < 2**32,
            "invalid codebook parameters")
    data = bytearray(pack("<II", b, count))
    word = bits = total = position = 0
    for i in range(1, count + 1):
        seed ^= (seed << 13) & 0xffffffff
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xffffffff
        # Restrict the suffix only, fixing the length and all byte
        # boundaries across both distributions of a given stream.
        head = seed >> 31
        length = b - 1 + head
        suffix = seed & (31 if order == "local" else (1 << (length - 1)) - 1)
        symbol = (head << (b - 2)) + suffix
        total += i * (symbol + 1)
        position += length
        word = (word << length) | (head << (length - 1)) | suffix
        bits += length
        while bits >= 8:
            bits -= 8
            data.append(word >> bits)
            word &= (1 << bits) - 1
    if bits:
        data.append(word << (8 - bits))
    return bytes(data), f"{total} {position}\n".encode("ascii")


def generate(b, order):
    require(type(b) is int and (b, order) in SAMPLES, "unknown codebook sample")
    return stream(b, order, COUNT, SEED)


def prepare(root):
    samples = ((f"{b}/{order}", *generate(b, order)) for b, order in SAMPLES)
    return trial.prepare(root, ("codebook.cpp", "codebook.rs"), COMMANDS, samples,
                         count=COUNT, seed=SEED)


def labels():
    for build, b, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{b}/{order}"
