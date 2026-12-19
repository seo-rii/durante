"""Compare index address availability at fixed visits, flags and dynamic work.

Both guests read an index and test a byte at the resulting offset. The
input controls how far apart the targets lie. A shuffle of branch outcomes
is independent of the permutation within each outcome. Only one operand
differs between the guests, and it denotes the same address at runtime.
"""
from functools import cache
from itertools import product
from random import Random
from struct import pack, unpack_from
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "sparse_compare.S"
ARCHIVE = model.HERE / "sparse-compare.json.gz"
SOURCE_SHA256 = "446deab21e80bf23bc625dbf3356f30326775e0db58dc99ce81d13c77216e4fd"
BINARY_SHA256 = {
    "direct": "ae52017a245e0c1b146554a1724baf8d14c0c48cb366a74c75f6954131643eb1",
    "calculated": "a7e686ec5c81cffd3d7ad593d35ac33987478fde41e1f000608990471ef7a227",
}
BEFORE = (transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT)
ROWS, ROUNDS = 1 << 18, 32
# One 64-byte line per target. The split layout moves the upper half
# of the near layout by 8 MiB without increasing the number of pages.
LINES = {"near": 256, "split": 256, "middle": 16384, "scan": ROWS, "stride": ROWS, "random": ROWS}
ORDERS = ("sorted", "mixed")
START, PASS = 10 + 6 * ROWS + 5, 2 + 10 * ROWS + 2
INSTRUCTIONS = START + ROUNDS * PASS + 12


@cache
def flags(order):
    require(order in ORDERS, "different sparse comparison order")
    values = bytearray([0] * (ROWS // 2) + [1] * (ROWS // 2))
    if order == "mixed":
        Random(62173).shuffle(values)
    ones = ROUNDS * sum(i for i, bit in enumerate(values) if bit) + ROWS * (ROWS // 2) * sum(range(ROUNDS))
    visits = ROWS * ROUNDS
    answer = pack("<QQ", visits * (visits - 1) // 2 - ones, ones)
    return bytes(values), benchmark.sha(answer)


@cache
def stdin(profile, order):
    """Traverse each parity separately so every pattern gets the same flags."""
    n = LINES[profile] // 2
    step = 17 if profile == "stride" else 1
    lanes = []
    for bit in (0, 1):
        slots = [2 * ((i * step) % n) + bit for i in range(n)]
        if profile not in ("scan", "stride"):
            Random(1729 + bit).shuffle(slots)
        if profile == "split":
            slots = [j + (ROWS // 2 if j >= n else 0) for j in slots]
        lanes.append(iter(slots * (ROWS // (2 * n))))
    return pack(f"<{ROWS}I", *(64 * next(lanes[bit]) for bit in flags(order)[0]))


def cases():
    forms = tuple(BINARY_SHA256)
    for i, (profile, order) in enumerate(product(LINES, ORDERS)):
        input_sha = benchmark.sha(stdin(profile, order))
        for form in (forms if i % 2 == 0 else forms[::-1]):
            yield dict(case=f"{form}-{profile}-{order}", form=form, profile=profile, order=order,
                       target_lines=LINES[profile], visits=ROWS * ROUNDS, instructions=INSTRUCTIONS,
                       input_sha256=input_sha, expected_sha256=flags(order)[1])


@cache
def samples(profile, order, *, previous=False):
    """Map exact instruction positions to sampled index and target addresses.

    Count distant, newly inserted pages as an independent diagnostic. It
    describes the same target stream in both ELFs, even when the clients
    use different address histories or do not charge these accesses.
    """
    data = stdin(profile, order)
    fill, head, latch, passes = [], [], [], []
    fill_pages, index_pages, pages = set(), set(), loop_controls.ComparisonPages(previous=previous)
    prior = None
    far = False
    cold = jumps = table_cost = 0
    for tick, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 10 <= pos < 10 + 6 * ROWS:
            index = (pos - 10) // 6
            fill.append(index + 1 != ROWS)
            fill_pages.add(index // 1024)
            continue
        turn, phase = divmod(pos - START, PASS)
        if not 0 <= turn < ROUNDS or phase < 2:
            continue
        if phase >= PASS - 2:
            passes.append(turn + 1 != ROUNDS)
            continue
        index, offset = divmod(phase - 2, 10)
        if offset >= 6:
            latch.append(index + 1 != ROWS)
        elif offset < 4:
            target, = unpack_from("<I", data, 4 * index)
            index_pages.add(index // 1024)
            head.append(bool(target & 64))
            fresh = pages.insert(target // 4096)
            cold += fresh
            distance = abs(target - prior) if prior is not None else 0
            if fresh and far and distance >= 524288:
                jumps += 1
                # For reference, the original direct table used three
                # distance bands. The comparison block has four instructions.
                table_cost += 4 * (128 if distance >= 4194304 else 64 if distance >= 1048576 else 32)
            far = distance >= 32768
            prior = target
    edges = fill, head, latch, passes
    raw = dict(blocks=tick, branch_pairs=sum(max(0, len(e) - 1) for e in edges),
               changes=sum(map(transitions, edges)), indirect=len(head))
    history = dict(fill_reads=len(fill), fill_regions=len(fill_pages), index_regions=len(fill_pages | index_pages),
                   cold_targets=cold, distant_targets=jumps, direct_table_delay_x4=table_cost)
    return raw, history


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different sparse comparison assembly")


def check_layout(direct, calculated):
    # LEA 4(%rsi),%rdi then MOV (%rsi),%eax or MOV -4(%rdi),%eax.
    a = bytes.fromhex("48 8d 7e 04 8b 46 00 f6 04 03 01 75")
    b = bytes.fromhex("48 8d 7e 04 8b 47 fc f6 04 03 01 75")
    require(direct.count(a) == 1 and direct.replace(a, b) == calculated, "different sparse comparison layout")


def build(work):
    check_source()
    files = {}
    obj = work / "sparse.o"
    for i, form in enumerate(BINARY_SHA256):
        binary = work / f"sparse{i}"
        subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DCALCULATED={i}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256[form], "different sparse comparison binary")
        files[form] = binary
    check_layout(*(p.read_bytes() for p in files.values()))
    return {s["case"]: benchmark.Case(files[s["form"]], stdin(s["profile"], s["order"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256.copy(), prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, matched_work = {}, {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        form, profile, order = spec["form"], spec["profile"], spec["order"]
        target, history = samples(profile, order)
        _, prior = samples(profile, order, previous=True)
        # Both forms must now produce the same counters. The prior client
        # could see the calculated index stream only during initialization.
        current = observations["current"]
        require(matched_work.setdefault((profile, order), current) == current,
                f"{spec['case']}: inconsistent work for the same addresses")
        row = dict(spec, **target, **history, native_ns=native_ns)
        for arm, work in observations.items():
            keyed = form == "direct" or arm == "current"
            delay = (prior if arm == "before" else history)["direct_table_delay_x4"]
            counts = dict(target, addresses=history["fill_reads"] + (target["indirect"] if keyed else 0),
                          regions=history["index_regions" if keyed else "fill_regions"],
                          load_delay_x4=delay if keyed else 0)
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in counts.items()) and not any(work[k] for k in (
                "serial_pairs", "parallel_pairs", "divides", "overlapped_divides", "excess_x4",
                "write_evictions", *model.native.REP_LOCALITY)), f"{spec['case']}: unexpected comparison samples")
            row[arm + "_addresses"] = work["addresses"]
            row[arm + "_regions"] = work["regions"]
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_load_delay_x4"] = work["load_delay_x4"]
        rows[form, profile, order] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    pairs = (("split", "near"), ("middle", "near"), ("random", "middle"), ("random", "scan"), ("stride", "scan"))
    comparisons = []
    for form, order in product(BINARY_SHA256, ORDERS):
        ratios = {f"{a}_over_{b}": ratio((form, a, order), (form, b, order)) for a, b in pairs}
        comparisons.append(dict(form=form, order=order, **ratios))
    matched = [dict(profile=p, order=o, calculated_over_direct=ratio(("calculated", p, o), ("direct", p, o)))
               for p, o in product(LINES, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
