"""Cross stride, working-set size and repeated qword updates within one executable."""
from functools import cache
from itertools import product
from math import gcd
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer, vector_update
from collect import require

SOURCE = model.HERE / "vector_sweep.S"
ARCHIVE = model.HERE / "vector-sweep.json.gz"
SOURCE_SHA256 = "c9c4468e529db0ffac338f5b181ea4ecb76bcc6ecfe348b32a5eb524734f78f9"
BINARY = "489f545c7f03693c465cdf8c71bf37e4515378fb5a101895437e908bc6cd7893"
START, INDEX, UPDATE, VISITS = 14, 5, 7, 1 << 24
INSTRUCTIONS = START + VISITS * (INDEX + UPDATE) + 9
WORDS = (128, 4096)
STRIDES = (1, 47)
SHIFTS = (0, 1, 2, 3, 4, 5, 7, 10)


def qword_fixture(words, stride, shift, spacing):
    """Seed all 4096 words. The mask and stride visit only multiples of spacing."""
    span = words * spacing
    require(0 < span <= 4096 and not span & (span - 1) and gcd(stride, span) == spacing
            and VISITS % (words << shift) == 0, "invalid qword layout")
    seeds = [(i * 271 + 1) * (1 << 33) + i for i in range(4096)]
    raw = pack("<4096Q2Q3I", *seeds, 19, 9, span - 1, stride, shift)
    gain = 10 * (VISITS // words)
    for i in range(0, span, spacing):
        seeds[i] += gain
    return raw, pack("<4096Q", *seeds)


def fixture(words, stride, shift):
    # Both odd strides permute the whole active power-of-two prefix.
    require(words in WORDS and stride in STRIDES and shift in SHIFTS, "invalid sweep")
    return qword_fixture(words, stride, shift, 1)


def grid(sizes, strides, shifts, inputs):
    for words, stride, shift in product(sizes, strides, shifts):
        raw, expected = inputs(words, stride, shift)
        yield dict(case=f"words-{words}-step-{stride}-shift-{shift}", words=words, stride=stride, shift=shift,
                   repeats=1 << shift, instructions=INSTRUCTIONS, input_sha256=benchmark.sha(raw),
                   expected_sha256=benchmark.sha(expected))


def cases():
    return grid(WORDS, STRIDES, SHIFTS, fixture)


def identity(registered=cases):
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "changed sweep assembly")
    return loop_controls.identity(registered(), SOURCE_SHA256, binary_sha256=BINARY,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def build(work, *, registered=cases, inputs=fixture):
    identity(registered)
    # The object basename is part of the registered ELF symbol table.
    obj, exe = work / "test.o", work / "sweep"
    subprocess.run(["as", "--64", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", exe, obj], check=True)
    require(benchmark.sha(exe.read_bytes()) == BINARY, "different sweep binary")
    files = {}
    for spec in registered():
        raw, _ = inputs(spec["words"], spec["stride"], spec["shift"])
        require(benchmark.sha(raw) == spec["input_sha256"], "different qword input")
        files[spec["case"]] = benchmark.Case(exe, raw, spec["expected_sha256"], INSTRUCTIONS)
    return files


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


@cache
def geometry(words, stride, shift):
    return vector_update.update_geometry(
        start=START, index=INDEX, update=UPDATE, visits=VISITS, instructions=INSTRUCTIONS,
        offset=lambda i: 8 * (((VISITS - i) >> shift) * stride % words))


def score(data, *, registered=cases, plan=geometry):
    prices = model.read_model()
    rows = {}
    runs = loop_controls.runs(data, identity(registered), registered(), loop_controls.expected)
    for spec, observations, native_ns in runs:
        key = spec["words"], spec["stride"], spec["shift"]
        row = dict(spec, **plan(*key), native_ns=native_ns)
        vector_update.check_observations(row, observations, prices, loads=2, depth=2, index=INDEX, update=UPDATE)
        rows[key] = row

    def ratios(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    smallest = min(k[0] for k in rows)
    comparisons = [dict(case=row["case"], over_single=ratios(k, (*k[:2], 0)),
                        over_contiguous=ratios(k, (k[0], 1, k[2])), over_small=ratios(k, (smallest, *k[1:])))
                   for k, row in rows.items()]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
