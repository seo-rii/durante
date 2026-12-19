"""Compare sequential and permuted SIMD reads with a live or overwritten index."""
from functools import cache
from itertools import pairwise, product
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "masked_read.S"
ARCHIVE = model.HERE / "masked-read.json.gz"
SOURCE_SHA256 = "c3a605d67cb15c167675b73da0dc957eaa0879fc5804d4fdf36993c3567643f3"
BINARY_SHA256 = "5c7001286e300bbecc101f9602ebfbd5b8f74c0638b1fedca462566332a82cb0"
FOOTPRINTS = (16 << 10, 2 << 20, 32 << 20)
ORDERS = ("sequential", "permuted")
INDICES = ("retained", "overwritten")
VISITS, PROBE = 1 << 21, 1_234_567
# Initialize all slots, dispatch once, then a 22-op lookup and 8-op latch.
# The final jump precedes the three stores, write and exit.
START = 32 + 5 * VISITS + 7
INSTRUCTIONS = START + 30 * VISITS + 14


def stdin(size, order, index):
    return pack("<III", size, ORDERS.index(order), INDICES.index(index))


def slot(i, size, order):
    if order == "permuted":
        for _ in range(3):
            i = i * 0x9e3779b1 % VISITS
            i ^= i >> 11
    return i % (size // 16)


def output(size, order):
    # Both maps visit every slot equally often, including after masking.
    # Bit 31 is fixed. The two varying sign bits are bits 7 and 15.
    slots = size // 16
    values = (VISITS << 31) + VISITS * (slots - 1) // 2
    masks = 8 * VISITS + sum(VISITS // 2 << k for k in (0, 1) if slots > 1 << (7 + 8 * k))
    probe = (1 << 31) | slot(PROBE, size, order)
    return pack("<3Q", values, masks, probe)


@cache
def sample_plan():
    fill, lookups, latch = [], [], []
    for blocks, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 32 <= pos < START - 7:
            fill.append((pos - 32) // 5 != VISITS - 1)
        visit, offset = divmod(pos - START, 30)
        if 0 <= visit < VISITS:
            if offset < 22:
                lookups.append(visit)
            else:
                latch.append(visit != VISITS - 1)
    # Three distinct conditional PCs. The pmovmskb result is always nonzero.
    pairs = sum(max(0, len(edge) - 1) for edge in (fill, lookups, latch))
    return dict(blocks=blocks, branch_pairs=pairs, changes=transitions(fill) + transitions(latch)), tuple(lookups)


@cache
def geometry(size, order):
    """The true offsets at sampled lookups, independent of address visibility."""
    offsets = [16 * slot(i, size, order) for i in sample_plan()[1]]
    return dict(sampled_pages=len({x // 4096 for x in offsets}),
                median_sample_gap_bytes=median(abs(x - y) for x, y in pairwise(offsets)))


@cache
def region_counts(size, order):
    """Replay sampled initialization and lookup pages from the guest schedule."""
    # The table is page-aligned. Its base translates all sets equally.
    writes = ((pos - 32) // 5 // 256 for pos in sample_positions(START - 7 - 5) if pos >= 32)
    reads = (16 * slot(i, size, order) // 4096 for i in sample_plan()[1])
    return stream.region_counts(writes, reads)


def cases():
    for size, order, index in product(FOOTPRINTS, ORDERS, INDICES):
        yield dict(case=f"{size}-{order}-{index}", active_bytes=size, order=order, index=index,
                   visits=VISITS, instructions=INSTRUCTIONS, input_sha256=benchmark.sha(stdin(size, order, index)),
                   expected_sha256=benchmark.sha(output(size, order)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different masked-read assembly")


def build(work):
    check_source()
    binary = work / "masked-read"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DBYTES={16 * VISITS}", f"-DPROBE={PROBE}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different masked-read binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["active_bytes"], s["order"], s["index"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    target, visits = sample_plan()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        size, order, index = spec["active_bytes"], spec["order"], spec["index"]
        row = dict(spec, **target, **geometry(size, order), native_ns=native_ns)
        for arm, work in observations.items():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            pages = region_counts(size, order) if arm == "current" else dict(addresses=0, regions=0)
            require(raw == target and all(work[k] == n for k, n in pages.items())
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                 "indirect", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected masked-read samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in (*pages, "pressure_x128"):
                row[f"{arm}_{key}"] = work[key]
        rows[size, order, index] = row

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(active_bytes=n, index=i,
                        permuted_over_sequential=ratio((n, "permuted", i), (n, "sequential", i)))
                   for n, i in product(FOOTPRINTS, INDICES)]
    matched = [dict(active_bytes=n, order=o,
                    overwritten_over_retained=ratio((n, o, "overwritten"), (n, o, "retained")))
               for n, o in product(FOOTPRINTS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), sampled_reads=len(visits),
                                    comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
