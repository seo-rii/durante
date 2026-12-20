"""Hold all element addresses fixed while switching which register selects the next row."""
from functools import cache
from itertools import product
from pathlib import Path
from struct import pack
import subprocess

from . import benchmark, default_model as model
from collect import require

SOURCE = Path(__file__).with_suffix(".S")
SOURCE_SHA256 = "c34b5a739be844aa9746c8309acb1af6508623b4d6723d7b716b1b9ec727c37e"
BINARY_SHA256 = "521b96f070b2d96a4601213a04a2794cce3f89704de3927e58022d0f4c7427ce"
REGISTRATION = "24ddfabdfc238d9a5097f9a12dc9d5f1ddad14edcbfd6d760133956ffd4ff072"
FORMS = ("copy", "checked")
SOURCES = ("loaded", "independent")
SIZES = {"hot": 1 << 8, "local": 1 << 15, "dispersed": 1 << 20}
# Fill in every intervening power of two without repeating the original inputs.
SCALES = {f"{1 << (k - 6)}KiB": 1 << k for k in range(9, 20) if 1 << k not in SIZES.values()}
SCALE_REGISTRATION = "1bb7af9e9626ddd0fe20480fb36ea482b805d14289fc807e31c54bd9332c6ff5"
ROWS = 1 << 20
VISITS = 999_997
# Read header and check bounds, fill all four columns, dispatch,
# read one element per iteration, jump to done, verify and emit.
INSTRUCTIONS = 23 + 11 * ROWS + 8 + 15 * VISITS + 1 + 17


@cache
def answer(rows, visits=VISITS):
    """Weight each read by the number of prefixes that include it."""
    row = total = prefixes = indices = positions = 0
    for remaining in range(visits, 0, -1):
        column = (0x9e3779b1 * remaining >> 30) & 3
        element = 4 * row + column
        row = (1664525 * row + 1013904223) % rows
        total += row
        prefixes += remaining * row
        indices += element
        positions += remaining * element
    return pack("<5Q", row, total, prefixes, indices, positions)


def stdin(form, source, size):
    rows = SIZES[size] if size in SIZES else SCALES[size]
    return pack("<II", 2 * FORMS.index(form) + SOURCES.index(source), rows)


def cases(sizes=SIZES):
    for form, source, size in product(FORMS, SOURCES, sizes):
        yield dict(case=f"{form}-{source}-{size}", form=form, source=source, size=size,
                   visits=VISITS, instructions=INSTRUCTIONS, active_bytes=16 * sizes[size],
                   input_sha256=benchmark.sha(stdin(form, source, size)),
                   expected_sha256=benchmark.sha(answer(sizes[size])))


def plan(sizes=SIZES):
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different feedback walk source")
    return dict(source_sha256=SOURCE_SHA256, binary_sha256=BINARY_SHA256, cases=list(cases(sizes)))


def prepare(work):
    return _prepare(work, SIZES, REGISTRATION)


def prepare_scales(work):
    return _prepare(work, SCALES, SCALE_REGISTRATION)


def _prepare(work, sizes, expected):
    registration = plan(sizes)
    require(model.fingerprint(registration) == expected, "different feedback walk inputs")
    binary = work / "feedback-walk"
    # GNU ld records the object basename in the executable symbol table.
    obj = work / "feedback.o"
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different feedback walk binary")
    return registration, {
        s["case"]: benchmark.Case(binary, stdin(s["form"], s["source"], s["size"]),
                                  s["expected_sha256"], s["instructions"])
        for s in registration["cases"]
    }
