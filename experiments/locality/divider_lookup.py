"""Compare dependent and independent pairs of unsigned DIVs with table lookups.

The first dividend is q*N+r. The second is a constant plus either q or
the first quotient. Both hardware remainders index the same N-entry table
directly. The only changed guest byte selects the LEA index register.
"""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "divider_lookup.S"
ARCHIVE = model.HERE / "divider-lookup.json.gz"
SOURCE_SHA256 = "511edb1ca293f472e17a1444e425fac8bab2b3a7529f5e76693540a807ebd336"
BINARY_SET = "9bce34915b44de55ab608e256bf51cc449e140eceae952e0dcc1b0c91523a856"
WIDTHS = (36, 44, 64)
MODES = ("free", "chain")
SEEDS = (17, 113)
HOT, LARGE = 11, 21
PROFILES = (*product((64,), (HOT, LARGE), SEEDS), (32, HOT, SEEDS[0]))
# Two complete large-table sweeps plus a prefix. The prefix prevents
# two permuted lookup orders from having identical full-sweep sums.
TRIPS = (1 << 22) + 257
STEP, EXIT = 12, 20
MASK = (1 << 64) - 1


def parameters(size, bits, seed):
    require((size, bits, seed) in PROFILES, "unknown divider lookup profile")
    n = 1 << bits
    mask = n - 1
    base_q = 1 << (size - bits - 1)
    base_b = (1 << (size - 2)) + (seed * 13 & mask)
    # The 32-bit form loads the same 64-bit temporaries before DIVL.
    # Neither of its operands may depend on truncation.
    require((base_q + n) * n <= 1 << size and base_b + base_q + n <= 1 << size,
            "divider lookup overflow")
    return dict(SIZE=size, BITS=bits, ENTRIES=n, BASE_Q=base_q, BASE_B=base_b,
                Q_STEP=0x9e3779b1 & mask, R_STEP=0x85ebca6b & mask,
                Q_START=seed * 31 & mask, R_START=seed * 19 & mask, SALT=seed * 29 & mask)


def answer(size, bits, seed, width, trips=TRIPS):
    """Sum complete permutations exactly, then replay the partial sweep."""
    require(width in WIDTHS and 0 < trips <= TRIPS, "invalid divider lookup work")
    p = parameters(size, bits, seed)
    n, q0, b0 = p["ENTRIES"], p["BASE_Q"], p["BASE_B"]
    rounds, tail = divmod(trips, n)
    # Both odd progressions and XOR with the salt permute [0,N).
    # Sum floor((x+i)/N) over i=0..N-1 equals x.
    left = right = rounds * n * (n - 1) // 2
    qa = rounds * n * q0 + left
    qb = rounds * (b0 + q0)

    def operands(i):
        q = q0 + (p["Q_START"] + i * p["Q_STEP"]) % n
        r = (p["R_START"] + i * p["R_STEP"]) % n
        return q, r

    for i in range(1, tail + 1):
        q, r = operands(i)
        second, index = divmod(b0 + q, n)
        qa += q
        qb += second
        left += r ^ p["SALT"]
        right += index ^ p["SALT"]
    q, r = operands(1)  # The loop counts down to one.
    groups = (width - 12) // 4
    return pack("<10Q", left, right, qa & MASK, qb & MASK,
                *(trips * groups * lane for lane in (3, 5, 7, 11)), q * n + r, (b0 + q) % n)


def setup(bits):
    return 3 + 6 * (1 << bits) + 11


def cases():
    for i, ((size, bits, seed), width) in enumerate(product(PROFILES, WIDTHS)):
        shared = dict(size=size, bits=bits, seed=seed, width=width, table_bytes=8 << bits,
                      trips=TRIPS, divides=2 * TRIPS, lookups=2 * TRIPS,
                      conditional_branches=(1 << bits) + TRIPS + 1, jumps=TRIPS + 2,
                      instructions=setup(bits) + TRIPS * (STEP + width) + EXIT,
                      expected_sha256=benchmark.sha(answer(size, bits, seed, width)))
        for mode in MODES if i % 2 == 0 else MODES[::-1]:
            yield dict(case=f"{mode}-u{size}-b{bits}-{seed}-{width}", mode=mode, **shared)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different divider lookup assembly")


def check_pair(free, chain):
    # lea (%rdi,%rcx),%rax vs lea (%rdi,%rax),%rax.
    index = bytes.fromhex("488d040f")
    require(free.count(index) == 1 and free.replace(index, bytes.fromhex("488d0407")) == chain,
            "different divider lookup pair")


def build(work):
    check_source()
    files, hashes = {}, {}
    obj = work / "divider-lookup.o"
    specs = iter(cases())
    for group in zip(specs, specs, strict=True):
        pair = {}
        for spec in group:
            name, mode = spec["case"], spec["mode"]
            params = parameters(spec["size"], spec["bits"], spec["seed"])
            flags = dict(params, TRIPS=TRIPS, GROUPS=(spec["width"] - 12) // 4,
                         INDEX="%rax" if mode == "chain" else "%rcx")
            target = work / name
            subprocess.run(["gcc", "-c", *(f"-D{k}={v}" for k, v in flags.items()), SOURCE, "-o", obj], check=True)
            subprocess.run(["ld", "-static", "--build-id=none", "-o", target, obj], check=True)
            pair[mode] = target.read_bytes()
            hashes[name] = benchmark.sha(pair[mode])
            files[name] = benchmark.Case(target, b"", spec["expected_sha256"], spec["instructions"])
        check_pair(**pair)
    require(model.fingerprint(hashes) == BINARY_SET, "different divider lookup binaries")
    return files


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARY_SET,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


@cache
def samples(bits, width):
    """Only the fill and DIV block have recurring conditional back edges."""
    start = setup(bits)
    stop = start + TRIPS * (STEP + width)
    fill, body = [], []
    divides = overlap = pressure = 0
    size = 1 << bits
    last = None
    far = False
    for blocks, target in enumerate(sample_positions(stop + EXIT), 1):
        if 3 <= target < start - 11:
            fill.append(target < start - 11 - 6)
        elif start <= target < stop:
            trip, offset = divmod(target - start, STEP + width)
            if offset >= STEP:
                body.append(trip + 1 < TRIPS)
                if offset - STEP < 16:
                    divides += 2
                overlap += width >= 40 and offset - STEP < 5
                # Each seed rotates the first residue ring. The sequence
                # of circular distances is identical for both guests.
                if last is not None:
                    step = (trip - last[1]) * 0x85ebca6b % size
                    distance = 8 * min(step, size - step)
                    cycles = 32 if distance >= 4194304 else 16 if distance >= 524288 else 8 if distance >= 32768 else 0
                    if blocks - last[0] > 8:
                        cycles = 0
                    if far:
                        pressure += (512 * cycles + width // 2) // width
                    far = bool(cycles)
                last = blocks, trip
    return dict(blocks=blocks, branch_pairs=sum(max(0, len(e) - 1) for e in (fill, body)),
                changes=transitions(fill) + transitions(body), sampled_divides=divides,
                independent_window=overlap, motion_pressure=pressure)


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        size, bits, seed, width, mode = (spec[k] for k in ("size", "bits", "seed", "width", "mode"))
        counts = samples(bits, width)
        row = dict(spec, **counts, native_ns=native_ns)
        for arm, work in observations.items():
            # Both DIVs are in a non-self block. Its first sixteen
            # instructions expose both operations, even when overlapped.
            # RDX is overwritten before either load, so there is no
            # entry-time address despite two real table reads.
            overlap = counts["independent_window"] if arm == "current" and mode == "free" else 0
            require(work["divides"] + work["overlapped_divides"] == counts["sampled_divides"]
                    and work["overlapped_divides"] == overlap
                    and all(work[k] == counts[k] for k in ("blocks", "branch_pairs", "changes"))
                    and not any(work[k] for k in ("periodic_changes", "serial_pairs", "parallel_pairs",
                                                 "addresses", "regions", "indirect", "write_evictions",
                                                 *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected divider lookup samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for k in ("pressure_x128", "excess_x4", "overlapped_divides"):
                row[arm + "_" + k] = work[k]
        require(row["current_pressure_x128"] - row["before_pressure_x128"] == counts["motion_pressure"],
                f"{spec['case']}: different lookup motion")
        rows[size, bits, seed, width, mode] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = []
    for (size, bits, seed), width in product(PROFILES, WIDTHS):
        prefix = size, bits, seed
        pair = ratio((*prefix, width, "chain"), (*prefix, width, "free"))
        error = {arm: abs(pair[arm] / pair["native"] - 1) for arm in ("before", "current")}
        cell = dict(size=size, table_bytes=8 << bits, seed=seed, width=width, chain_over_free=pair, ratio_error=error)
        for mode in MODES:
            cell[mode + "_over_short"] = ratio((*prefix, width, mode), (*prefix, WIDTHS[0], mode))
        comparisons.append(cell)
    footprints = [dict(seed=s, width=w, mode=m, large_over_hot=ratio((64, LARGE, s, w, m), (64, HOT, s, w, m)))
                  for s, w, m in product(SEEDS, WIDTHS, MODES)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, footprints=footprints)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
