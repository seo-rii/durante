"""Compare dense branch periods with occasional swaps and matched random outcomes.

A second test chooses an extra block once per eight visits. Its position
varies independently of the target branch, even for exact input periods.
"""
from bisect import bisect_right
from functools import cache
from itertools import accumulate, product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "branch_period.S"
ARCHIVE = model.HERE / "branch-period.json.gz"
SOURCE_SHA256 = "72cd15ddd4478d01dda33e2d8a66e1189960dd074bb5a615dc7d406aea560eb5"
BINARY_SHA256 = "eb51fa73e4f70f2b173911b20dd7d1cf3137d21bad56cec2fc67aa80009ffbe1"
PERIODS = (12, 15, 16, 17, 18, 20, 22, 24, 30, 31, 32, 33, 34)
ORDERS = ("exact", "noisy", "random")
# Two divisors of the common visit count cover every period without a
# truncated motif. Both tables use eleven pages of the same aligned ELF.
LENGTHS = (44640, 44880)
CAPACITY = 11 * 4096
VISITS = 8_347_680
START, HEAD, ARM, LATCH = 15, 3, 4, 4
INSTRUCTIONS = START + VISITS * (HEAD + ARM) + VISITS // 8 * LATCH + 13


@cache
def markers(length):
    """Count eight visits per marker, wrapping only at the final marker."""
    rng = Random(873109)
    data = bytearray(length)
    for i in range(0, length - 8, 8):
        data[i + rng.randrange(8)] = 1
    data[-1] = 1
    return bytes(data)


@cache
def fixture(period, order):
    """Preserve the joint histogram of direction and marker within each triple."""
    require(period in PERIODS and order in ORDERS, "unknown branch period")
    length = next(n for n in LENGTHS if n % period == 0)
    motif = bytearray(period - period // 2) + b"\1" * (period // 2)
    Random(61021 + period).shuffle(motif)
    require((motif + motif).find(motif, 1) == period, "shorter branch period")
    data = motif * (length // period)
    marked = markers(length)
    rng = Random(492013 + period)
    if order == "noisy":
        # Swap one complementary pair per complete 128-byte tile.
        for start in range(0, length - 127, 128):
            places = [i for i in range(start, start + 128) if not marked[i]]
            i = rng.choice(places)
            j = rng.choice([j for j in places if data[j] != data[i]])
            data[i], data[j] = data[j], data[i]
    elif order == "random":
        for flag in (0, 1):
            positions = [i for i, v in enumerate(marked) if v == flag]
            values = [data[i] for i in positions]
            rng.shuffle(values)
            for i, v in zip(positions, values, strict=True):
                data[i] = v
    return bytes(2 * v + 4 * m for v, m in zip(data, marked, strict=True))


def stdin(data):
    return data.ljust(CAPACITY, b"\0") + pack("<I", len(data))


def cases():
    for period, order in product(PERIODS, ORDERS):
        data = fixture(period, order)
        n = len(data)
        passes, tail = divmod(VISITS, n)
        require(not tail and n <= CAPACITY and n % 8 == 0, "incomplete branch traversal")
        taken = [i for i, v in enumerate(data, 1) if v & 2]
        right = passes * sum(taken) + n * len(taken) * passes * (passes - 1) // 2
        left = VISITS * (VISITS + 1) // 2 - right
        yield dict(case=f"period-{period}-{order}", period=period, order=order, rows=n, passes=passes,
                   visits=VISITS, taken=passes * len(taken), instructions=INSTRUCTIONS,
                   input_sha256=benchmark.sha(stdin(data)), expected_sha256=benchmark.sha(pack("<QQ", left, right)))


@cache
def sample_plan(length):
    """Locate the two tests and optional latch by instruction ordinal."""
    starts = list(accumulate((HEAD + ARM + LATCH * m for m in markers(length)), initial=0))
    heads, arms, latches = [], [], []
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        turn, offset = divmod(target - START, starts[-1])
        if not 0 <= turn < VISITS // length:
            continue
        i = bisect_right(starts, offset) - 1
        pos = offset - starts[i]
        if pos < HEAD:
            heads.append(i)
        elif pos < HEAD + ARM:
            arms.append(i)
        else:
            latches.append((i, turn * length + i != VISITS - 1))
    fixed = dict(blocks=blocks, addresses=len(heads) + len(arms), regions=len({i // 4096 for i in heads + arms}))
    return fixed, heads, arms, latches


@cache
def samples(period, order):
    data = fixture(period, order)
    fixed, heads, arms, latches = sample_plan(len(data))
    # Each direction has its own marker test and its own latch PC.
    edges = ([data[i] & 2 for i in heads], [], [], [], [])
    for i in arms:
        edges[1 + bool(data[i] & 2)].append(data[i] & 4)
    for i, more in latches:
        edges[3 + bool(data[i] & 2)].append(more)
    return dict(fixed, branch_pairs=sum(max(0, len(e) - 1) for e in edges),
                changes=sum(map(transitions, edges))), transitions(edges[0])


def source_hash():
    digest = benchmark.sha(SOURCE.read_bytes())
    require(digest == SOURCE_SHA256, "different branch period assembly")
    return digest


def build(work):
    source_hash()
    binary = work / "branch-period"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DCAPACITY={CAPACITY}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different branch period binary")
    return {s["case"]: benchmark.Case(binary, stdin(fixture(s["period"], s["order"])), s["expected_sha256"],
                                       INSTRUCTIONS) for s in cases()}


def identity():
    return loop_controls.identity(cases(), source_hash(), binary_sha256=BINARY_SHA256,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        key = spec["period"], spec["order"]
        counts, head_changes = samples(*key)
        row = dict(spec, **counts, head_changes=head_changes, native_ns=native_ns)
        for arm, work in observations.items():
            raw = {k: work[k] for k in counts}
            raw["changes"] += work["periodic_changes"]
            require(raw == counts and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                  "excess_x4", "write_evictions", "overlapped_divides",
                                                  "load_delay_x4", "bounded_hops", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected branch period samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_periodic_changes"] = work["periodic_changes"]
            row[arm + "_pressure_x128"] = work["pressure_x128"]
        rows[key] = row

    def ratio(period, a, b):
        return {arm: rows[period, a][arm + "_ns"] / rows[period, b][arm + "_ns"]
                for arm in ("native", "before", "current")}

    comparisons = [dict(period=p, random_over_exact=ratio(p, "random", "exact"),
                        noisy_over_exact=ratio(p, "noisy", "exact"), random_over_noisy=ratio(p, "random", "noisy"))
                   for p in PERIODS]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
