"""Alternate two half-table streams at equal work and total distance.

Every edge joins different halves. Each row is both source and target
once per circuit, so the sum of absolute hops is twice the difference
between the sums of the two halves, independent of either permutation.
"""
from array import array
from functools import cache
from itertools import product
from random import Random
from struct import pack

from . import benchmark, default_model as model, row_motion
from collect import require

WIDTHS = (9, 15)
ORDERS = ("paired", "local", "global")
TILE = 64
REGISTRATION = "58b87a196ca12cfad7546056429ebf8b2c77a94aa8af380f7478535defc00033"


def encode(half, order, visits):
    """Return the first row, serialized links and five assembly checksums."""
    require(order in ORDERS and half > 0 and half % TILE == 0 and visits > 0, "invalid row interleave")
    left = array("I", range(half))
    right = array("I", reversed(range(half, 2 * half)))
    random = Random(0x51D3)
    for side in (left, right):
        if order == "global":
            random.shuffle(side)
        elif order == "local":
            for start in range(0, half, TILE):
                part = side[start:start + TILE]
                random.shuffle(part)
                side[start:start + TILE] = part

    size = 2 * half
    sequence = array("I", [0]) * size
    sequence[::2], sequence[1::2] = left, right
    links = array("I", [0]) * size
    rounds, tail = divmod(visits, size)
    total = prefixes = distance = lengths = 0
    for i, row in enumerate(sequence):
        nxt = sequence[(i + 1) % size]
        links[row] = nxt
        # The j-th occurrence contributes to all remaining prefixes,
        # starting with its own at position i + j * size.
        repeats = rounds + (i < tail)
        weight = repeats * (visits - i) - size * repeats * (repeats - 1) // 2
        total += nxt * repeats
        prefixes += nxt * weight
        distance += abs(nxt - row) * repeats
        lengths += abs(nxt - row) * weight
    return sequence[0], links.tobytes(), pack("<5Q", sequence[tail], total, prefixes, distance, lengths)


@cache
def ring(order):
    return encode(row_motion.ROWS // 2, order, row_motion.VISITS)


def stdin(form, width, order):
    first, links, _ = ring(order)
    return pack("<III4084x", row_motion.FORMS.index(form), width, first) + links


def cases():
    for form, width, order in product(row_motion.FORMS, WIDTHS, ORDERS):
        yield dict(case=f"{form}-{width}-{order}", form=form, width=width, order=order,
                   visits=row_motion.VISITS, instructions=row_motion.INSTRUCTIONS,
                   table_bytes=4 * width * row_motion.ROWS,
                   input_sha256=benchmark.sha(stdin(form, width, order)),
                   expected_sha256=benchmark.sha(ring(order)[2]))


def plan():
    row_motion.check_source()
    return dict(source_sha256=row_motion.SOURCE_SHA256, binary_sha256=row_motion.BINARY_SHA256,
                cases=list(cases()))


def prepare(work):
    registration = plan()
    require(model.fingerprint(registration) == REGISTRATION, "different interleaved rows")
    binary = row_motion.build_binary(work)
    return registration, {
        s["case"]: benchmark.Case(binary, stdin(s["form"], s["width"], s["order"]),
                                  s["expected_sha256"], s["instructions"])
        for s in registration["cases"]
    }
