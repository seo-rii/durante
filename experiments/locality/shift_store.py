"""Compare serial and independent integer shifts in a write-only self-loop."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "shift_store.S"
ARCHIVE = model.HERE / "shift-store.json.gz"
SOURCE_SHA256 = "cbc9bf062776c61894184f498508f4c71e6ec8a9128d483ae028b8e2a733dffb"
BINARY_SHA256 = "0d409c6c55ef538ddf2b4ff90f7aa9d9debc732f2a5c47903b5fe0bbe3c37094"
SEEDS = (0x23456789, 0x5E13CA74, 0xD90B62F3)
LANES = {"serial": ((3, 7, 13), (), ()), "parallel": ((3,), (7,), (13,))}
SHIFTS = (6, 3)
KERNELS = tuple(product(LANES, SHIFTS))
VISITS = 1 << 22
WORDS = {"fixed": 1, "ring": 4096, "linear": VISITS}
# Dispatch, then five instructions per 4 KiB page, including the guard.
START = 16 + 5 * (VISITS // 1024 + 1) + 7
WIDTH = 26
END = START + VISITS * WIDTH
INSTRUCTIONS = END + 24


def stdin(layout, shifts, span):
    return pack("<II", KERNELS.index((layout, shifts)), WORDS[span] - 1)


def apply(columns, value):
    """Apply a linear map over GF(2) to one 32-bit word."""
    result = 0
    while value:
        bit = value & -value
        result ^= columns[bit.bit_length() - 1]
        value ^= bit
    return result


@cache
def power(distances, k):
    """Columns of the state transition for 2**k iterations."""
    if k:
        half = power(distances, k - 1)
        return tuple(apply(half, column) for column in half)
    columns = []
    for i in range(32):
        value = 1 << i
        for distance in distances:
            value ^= (value << 1) & 0xffffffff
            value ^= value >> distance
        columns.append(value)
    return tuple(columns)


def state(layout, visits):
    values = list(SEEDS)
    for i, distances in enumerate(LANES[layout]):
        for k in range(visits.bit_length()):
            if distances and visits & (1 << k):
                values[i] = apply(power(distances, k), values[i])
    return values


def output(layout, words, visits=VISITS):
    require(0 < words <= visits and not words & (words - 1) and visits % words == 0, "incomplete ring")
    # Only the last complete pass survives. Both shift counts implement
    # the same state transition and must return the same values.
    def word(index):
        a, b, c = state(layout, visits - words + index + 1)
        return a ^ b ^ c

    return pack("<7I", *state(layout, visits), word(0), word((words - 1) // 2), word(words - 1), 0x13579bdf)


@cache
def plan():
    checks, hot = [], []
    for blocks, position in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 16 <= position < START - 7:
            page, offset = divmod(position - 16, 5)
            if offset >= 3:
                checks.append(page)
        elif START <= position < END:
            hot.append(divmod(position - START, WIDTH))
        else:
            require(position == 0, "unexpected setup or output sample")
    require(checks[-1] < VISITS // 1024 and hot[-1][0] < VISITS - 1, "sampled a loop exit")
    return blocks, len(checks) + len(hot) - 2, tuple(hot)


@cache
def samples(layout):
    blocks, pairs, hot = plan()
    # Each mix is six dependent instructions. With this block length the
    # ordinary bound counts every copy. Only offsets 0..3 report excess.
    chain = 6 * max(map(len, LANES[layout]))
    excess = max(0, 4 * chain - WIDTH)
    return dict(blocks=blocks, branch_pairs=pairs, changes=0,
                excess_x4=excess * sum(offset < 4 for _, offset in hot))


def cases():
    for (layout, shifts), span in product(KERNELS, WORDS):
        words = WORDS[span]
        yield dict(case=f"{layout}{shifts}-{span}", layout=layout, shifts=shifts, span=span,
                   active_bytes=4 * words, passes=VISITS // words, visits=VISITS, instructions=INSTRUCTIONS,
                   input_sha256=benchmark.sha(stdin(layout, shifts, span)),
                   expected_sha256=benchmark.sha(output(layout, words)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different shift-store assembly")


def build(work):
    check_source()
    binary = work / "shift-store"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different shift-store binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["layout"], s["shifts"], s["span"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        layout, shifts, span = spec["layout"], spec["shifts"], spec["span"]
        target = samples(layout)
        for work in observations.values():
            require(all(work[k] == v for k, v in target.items()) and work["pressure_x128"] > 0
                    and not work.get("periodic_changes", 0)
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected shift-store samples")
        old, new = observations["before"], observations["current"]
        require(old["addresses"] == old["regions"] == 0, "baseline counted a write as a read")
        rows[layout, shifts, span] = dict(spec, **target, native_ns=native_ns,
                                          before_ns=model.estimate_ns(old, prices),
                                          current_ns=model.estimate_ns(new, prices),
                                          before_pressure_x128=old["pressure_x128"],
                                          current_pressure_x128=new["pressure_x128"],
                                          current_addresses=new["addresses"], current_regions=new["regions"])

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(layout=layout, span=span,
                        six_over_three=ratio((layout, 6, span), (layout, 3, span)))
                   for layout, span in product(LANES, WORDS)]
    matched = [dict(shifts=shifts, span=span,
                    serial_over_parallel=ratio(("serial", shifts, span), ("parallel", shifts, span)))
               for shifts, span in product(SHIFTS, WORDS)]
    footprints = [dict(layout=layout, shifts=shifts,
                       linear_over_ring=ratio((layout, shifts, "linear"), (layout, shifts, "ring")),
                       fixed_over_ring=ratio((layout, shifts, "fixed"), (layout, shifts, "ring")))
                  for layout, shifts in KERNELS]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, matched=matched,
                                    footprints=footprints)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
