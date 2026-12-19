"""Measure a single load from a stationary or advanced record base.

The same index stream, records, branches and weighted sum apply to both
layouts. Advancing a disposable pointer after a read should disqualify
the observation for delay even on a distant reversal to a new page.
"""
from functools import cache
from struct import iter_unpack, pack, unpack_from
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .sparse_compare import LINES, ROWS, stdin
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "base_motion.S"
ARCHIVE = model.HERE / "base-motion.json.gz"
SOURCE_SHA256 = "5e69c6ee605f362d285567571cc1d35c64a32d5c1b5b9cdf1a65c2ffd6803f35"
BINARY_SHA256 = {
    "stationary": "689375f991842c1873d054812865735ee50f0f540c9e64eab476fb4159759450",
    "advanced": "79c8c56ed844d3243bccc480131fcdd0e2eee1102d8759f99fcd49267ab23485",
}
BEFORE = (transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT)
ROUNDS = 16
# Each visit runs key (3), then visit (8) including the conditional.
START, SPAN = 10 + 6 * ROWS + 4, 2 + 11 * ROWS + 2
INSTRUCTIONS = START + ROUNDS * SPAN + 11


@cache
def answer(profile):
    # Each record contributes its line number times its one-based
    # position across all passes. Compute the position sum directly.
    advance = ROWS * sum(range(ROUNDS))
    total = sum((i * ROUNDS + advance) * (offset // 64)
                for i, (offset,) in enumerate(iter_unpack("<I", stdin(profile, "sorted")), 1))
    return pack("<Q", total)


def cases():
    forms = tuple(BINARY_SHA256)
    for i, profile in enumerate(LINES):
        input_sha = benchmark.sha(stdin(profile, "sorted"))
        expected = benchmark.sha(answer(profile))
        for form in (forms if i % 2 == 0 else forms[::-1]):
            yield dict(case=f"{form}-{profile}", form=form, profile=profile, visits=ROWS * ROUNDS,
                       instructions=INSTRUCTIONS, input_sha256=input_sha, expected_sha256=expected)


@cache
def samples(profile):
    """Replay the shared page history and count two consecutive long steps.

    Only the eight-instruction visit has a single read and an outgoing
    conditional edge to another block. Its record array directly follows
    the offsets, which also participate in the page history.
    """
    data = stdin(profile, "sorted")
    pages = [{} for _ in range(1024)]
    fill, visits, passes = [], [], []
    addresses = regions = reversals = large = 0
    previous = direction = last_tick = 0
    for tick, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 10 <= pos < START - 4:
            index = (pos - 10) // 6
            fill.append(index + 1 != ROWS)
        else:
            turn, phase = divmod(pos - START, SPAN)
            if not 0 <= turn < ROUNDS or phase < 2:
                continue
            if phase >= SPAN - 2:
                passes.append(turn + 1 != ROUNDS)
                continue
            index, step = divmod(phase - 2, 11)
            if step >= 3:
                offset, = unpack_from("<I", data, 4 * index)
                visits.append(index + 1 != ROWS)
                cold = loop_controls.new_page(pages, (4 * ROWS + offset) // 4096)
                regions += cold
                addresses += 1
                distance = abs(offset - previous)
                sign = 0
                if last_tick and tick - last_tick <= 256 and distance >= 512 * 1024:
                    sign = 1 if offset > previous else -1
                    if cold and sign == -direction:
                        reversals += 1
                        large += distance >= 4 * 1024 * 1024
                previous, direction, last_tick = offset, sign, tick
                continue
        addresses += 1
        regions += loop_controls.new_page(pages, index // 1024)
    edges = fill, visits, passes
    counts = dict(blocks=tick, branch_pairs=sum(max(0, len(e) - 1) for e in edges),
                  changes=sum(map(transitions, edges)), addresses=addresses, regions=regions)
    # In an eight-instruction block 64 cycles add 128 units, 128 add 256.
    return counts, dict(reads=len(visits), reversals=reversals, large=large, delay_x4=128 * (reversals + large))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different base motion assembly")


def check_layout(stationary, advanced):
    # MOV (%rbx),%rax followed by LEA 64(%rbx),%rdx or LEA 64(%rbx),%rbx.
    a = bytes.fromhex("48 8b 03 48 8d 53 40")
    b = bytes.fromhex("48 8b 03 48 8d 5b 40")
    require(stationary.count(a) == 1 and stationary.replace(a, b) == advanced, "different base motion layout")


def build(work):
    check_source()
    files = {}
    obj = work / "base.o"
    for i, form in enumerate(BINARY_SHA256):
        binary = work / f"base{i}"
        subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DADVANCE={i}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256[form], "different base motion binary")
        files[form] = binary
    check_layout(*(p.read_bytes() for p in files.values()))
    return {s["case"]: benchmark.Case(files[s["form"]], stdin(s["profile"], "sorted"),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256.copy(), prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, counters = {}, {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        form, profile = spec["form"], spec["profile"]
        counts, movement = samples(profile)
        row = dict(spec, **counts, **movement, native_ns=native_ns)
        for arm, work in observations.items():
            delay = movement["delay_x4"] if form == "stationary" and arm == "current" else 0
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in counts.items()) and work["load_delay_x4"] == delay and
                    not any(work[k] for k in ("serial_pairs", "parallel_pairs", "indirect", "divides", "excess_x4",
                                              "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected base motion samples")
            baseline = dict(work, load_delay_x4=0)
            require(counters.setdefault((profile, arm), baseline) == baseline, "different work across base updates")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_load_delay_x4"] = delay
        rows[form, profile] = row
    matched = [dict(profile=p, stationary_over_advanced={
        arm: rows["stationary", p][arm + "_ns"] / rows["advanced", p][arm + "_ns"]
        for arm in ("native", "before", "current")}) for p in LINES]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
