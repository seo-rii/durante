"""Compare long repeated paths, recurring fragments and shuffled forks.

Three changing sites share one hot lookup table. Keep their joint outcome
counts exact while changing the number of independent decisions per visit.
"""
from functools import cache
from itertools import product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "fork_history.S"
ARCHIVE = model.HERE / "fork-history.json.gz"
SOURCE_SHA256 = "3dee1cb9a5f35c46bd46e5a747436619a09c6bdafed47ec853c6e2da235cb32b"
BINARY_SHA256 = "16cfee708e79e498087b7798374f2aef81ea6cdf220df114c618c28691f0b2b1"
BEFORE = (transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT)
GROUPS = ("independent", "paired", "locked")
SKEWS = ("balanced", "biased")
ORDERS = ("repeat", "fragments", "shuffled")
ROWS = 1 << 16
ROUNDS = 64
VISITS = ROWS * ROUNDS
INSTRUCTIONS = 13 + 27 * VISITS + 13


@cache
def tokens(order):
    """Use every six-bit token equally often. Reserve 63 for the final arm."""
    rng = Random(728423)

    def shuffled(copies):
        values = bytearray(range(64)) * copies
        values.pop()
        rng.shuffle(values)
        values.append(63)
        return bytes(values)

    if order == "repeat":
        return shuffled(1) * (ROWS // 64)
    if order == "shuffled":
        return shuffled(ROWS // 64)
    require(order == "fragments", "unknown fork order")
    # A fragment spans 96 blocks. Every 128-block window crosses at
    # least one gap of freshly mixed visits. Each 256 visits still
    # contains exactly four copies of every token.
    pool = shuffled(3)
    pieces = [pool[i:i + 16] for i in range(0, len(pool), 16)]
    gaps = [4, 4, 8] * 4
    result = bytearray()
    for _ in range(ROWS // 256):
        rng.shuffle(pieces)
        rng.shuffle(gaps)
        fresh = shuffled(1)
        offset = 0
        for piece, gap in zip(pieces, gaps, strict=True):
            result.extend(piece)
            result.extend(fresh[offset:offset + gap])
            offset += gap
    return bytes(result)


@cache
def stdin(group, skew, order):
    # Three independent two-bit fields per token. Paired forks share
    # the first and last outcome, locked forks repeat the first twice.
    indices = {"independent": (0, 1, 2), "paired": (0, 1, 0), "locked": (0, 0, 0)}[group]
    mask = {"balanced": 1, "biased": 3}[skew]
    flags = bytes(sum(1 << i for i, k in enumerate(indices) if (v >> (2 * k)) & mask == mask)
                  for v in range(64))
    return tokens(order).translate(flags + bytes(192))


def answer(data):
    # Sum the loop counter at position i across all passes. A set bit
    # subtracts this weight in place of adding it.
    start = ROWS * ROUNDS * (ROUNDS + 1) // 2
    total = VISITS * (VISITS + 1) // 2
    sums = [total - 2 * sum(start - ROUNDS * i for i, flags in enumerate(data) if flags & bit)
            for bit in (1, 2, 4)]
    return pack("<3q", *sums)


def distinct_paths(data, blocks):
    """Count exact circular PC windows beginning at the first fork."""
    full, tail = divmod(blocks, 6)
    # Each fork PC is fixed. Only the following arm encodes its bit.
    mask = (1 << (tail // 2)) - 1
    padded = data + data[:full]
    return len({(padded[i:i + full], padded[i + full] & mask) for i in range(len(data))})


@cache
def _spec(group, skew, order):
    data = stdin(group, skew, order)
    return dict(case=f"{group}-{skew}-{order}", group=group, skew=skew, order=order,
                instructions=INSTRUCTIONS, visits=VISITS, period_blocks=6 * (data + data).find(data, 1),
                paths_64=distinct_paths(data, 64), paths_128=distinct_paths(data, 128),
                joint=[data.count(i) for i in range(8)], input_sha256=benchmark.sha(data),
                expected_sha256=benchmark.sha(answer(data)))


def cases():
    for key in product(GROUPS, SKEWS, ORDERS):
        spec = _spec(*key)
        yield dict(spec, joint=spec["joint"].copy())


@cache
def samples(group, skew, order):
    """Replay only regular instruction samples, independent of path pricing."""
    data = stdin(group, skew, order)
    previous = {}
    pairs = changes = indirect = 0
    for blocks, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        visit, offset = divmod(pos - 13, 27)
        if not 0 <= visit < VISITS:
            require(pos == 0, "unexpected setup or output sample")
            continue
        fork, offset = divmod(offset, 9)
        taken = bool(data[visit % ROWS] & (1 << fork))
        if offset < 6:
            key, outcome = fork, taken
            indirect += 1
        else:
            key, outcome = (fork, taken), fork != 2 or visit != VISITS - 1
        if key in previous:
            pairs += 1
            changes += previous[key] != outcome
        previous[key] = outcome
    return dict(blocks=blocks, addresses=0, regions=0, indirect=indirect,
                branch_pairs=pairs, changes=changes, divides=0, excess_x4=0)


def build(work):
    check_source()
    binary = work / "fork-history"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different fork history binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["group"], s["skew"], s["order"]),
                                      s["expected_sha256"], INSTRUCTIONS) for s in cases()}


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different fork history assembly")


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        key = spec["group"], spec["skew"], spec["order"]
        target = samples(*key)
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "write_evictions",
                                                 *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected fork samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("periodic_changes", "pressure_x128", "load_delay_x4"):
                row[arm + "_" + field] = work[field]
        rows[key] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(group=g, skew=s,
                        shuffled_over_repeat=ratio((g, s, "shuffled"), (g, s, "repeat")),
                        shuffled_over_fragments=ratio((g, s, "shuffled"), (g, s, "fragments")),
                        fragments_over_repeat=ratio((g, s, "fragments"), (g, s, "repeat")))
                   for g, s in product(GROUPS, SKEWS)]
    correlations = [dict(skew=s, order=o,
                         paired_over_independent=ratio(("paired", s, o), ("independent", s, o)),
                         locked_over_independent=ratio(("locked", s, o), ("independent", s, o)))
                    for s, o in product(SKEWS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, correlations=correlations)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
