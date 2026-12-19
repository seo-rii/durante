"""Compare register-only loops with reset, preserved and incremented state."""
from bisect import bisect_right
from functools import cache
from itertools import accumulate, product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_targets

SOURCE = model.HERE / "loop_restart.S"
ARCHIVE = model.HERE / "loop-restart.json.gz"
SOURCE_SHA256 = "3f60794b5276a82177a59fb249af5e8002b81c7336b0c659c78083b843f55287"
BINARIES = {
    "rotate": "c7ba037956cae8aac880fe419a6ff2a7bad09a4e55fa84002e227e0c8048c075",
    "mul": "358b2c449db24f6f0b9b66b1051c588c420e44c1962d089c2a8d8ad59ca29424",
    "rotate-carry": "20c6d327c934869371c0e29c1c8e0b7192562c4340bbbc4659bdf391b52ff2b3",
    "mul-carry": "be52140dbb5e53efded34322db79b44cbee2dd282971daf8ec716c8a0a96be2b",
    "rotate-add": "a60a150692c64142bb873f1062a15175f761c6171b260939f0bd2b4dc4170639",
    "mul-add": "ffbfce43360f2867d46db18046a6fc6af5822e607c7155bd8c51ac69674a0449",
}
# The state survives a table wrap. Recompute with carried_checksum()
# when changing the fixtures. Pin both output words here to avoid
# evaluating 536 million iterations on every archive replay.
CARRIED_OUTPUTS = {
    (8, "rotate-carry", "fixed"): "a573e502e2fd0f00c02c412eba5262d3",
    (8, "rotate-carry", "jitter"): "6ef51e0cc8021000e547cbac4321983b",
    (8, "rotate-carry", "ordered"): "54fd4c02aeff0f001195da1672e1d5fc",
    (8, "rotate-carry", "shuffled"): "5964297f5ffd0f00033c16941b7fdad9",
    (8, "mul-carry", "fixed"): "0000801f44001000000040faeaeb5ef6",
    (8, "mul-carry", "jitter"): "008d45f1fffe0f00000e55a6c319aee2",
    (8, "mul-carry", "ordered"): "0000e00ede011000000058fe688edc41",
    (8, "mul-carry", "shuffled"): "005e9c931efe0f00002c26686d4461c0",
    (16, "rotate-carry", "fixed"): "bbbcd829e2ff070061c7ac62dc97c1fc",
    (16, "rotate-carry", "jitter"): "2ecbb43c57ff07008ffd36078e501bff",
    (16, "rotate-carry", "ordered"): "1ee3ddebbe0008000276628926eca203",
    (16, "rotate-carry", "shuffled"): "158c4c5abb01080082e9ab877ec44d0b",
    (16, "mul-carry", "fixed"): "000040c3bcff0700000020224474c0ff",
    (16, "mul-carry", "jitter"): "00f2f1f3f9fd0700002a5cf200b8a8f5",
    (16, "mul-carry", "ordered"): "000070100c01080000000495c16fb602",
    (16, "mul-carry", "shuffled"): "805bdd5e0002080000b02e6468a60416",
    (8, "rotate-add", "fixed"): "57a2e53427ff0f0008b8a459f57cc409",
    (8, "rotate-add", "jitter"): "b89ea31e020210000a7fb9b05f8a041f",
    (8, "rotate-add", "ordered"): "5dab0a101002100070c3193f7a4d5610",
    (8, "rotate-add", "shuffled"): "5a4b3b055c021000a36f998d750b331d",
    (8, "mul-add", "fixed"): "0000004fd1fd0f000000c0217c1d43e4",
    (8, "mul-add", "jitter"): "80cc5962e0fd0f0000445cccd32b67e1",
    (8, "mul-add", "ordered"): "0000484b0700100000002811b3bace1d",
    (8, "mul-add", "shuffled"): "009250decffe0f0080744d9033ebd7e2",
    (16, "rotate-add", "fixed"): "565b649569010800dc07f3ca1c59570b",
    (16, "rotate-add", "jitter"): "9a85d57f3f0008003e02e808ee331b02",
    (16, "rotate-add", "ordered"): "bbfa37aa62ff0700dc512eb097da09f5",
    (16, "rotate-add", "shuffled"): "b76dae602aff07005721c4fbe6a36ef6",
    (16, "mul-add", "fixed"): "0000c002a6fe07000000a001b676e1e9",
    (16, "mul-add", "jitter"): "40433a2cc403080040cdd48aba86981f",
    (16, "mul-add", "ordered"): "0000001eb3ff0700000098f7c91bc800",
    (16, "mul-add", "shuffled"): "c020d60335010800c0d08cea6485c809",
}
OPERATIONS = ("rotate", "mul")
MEANS = (8, 16)
ORDERS = ("fixed", "jitter", "ordered", "shuffled")
ROWS, VISITS = 1 << 14, 1 << 24
START, HEADER, INNER, LATCH, END = 13, 4, 6, 7, 12
MASK = (1 << 32) - 1


@cache
def fixture(mean, order):
    require(mean in MEANS and order in ORDERS, "unknown restart pattern")
    if order == "fixed":
        data = [mean] * ROWS
    elif order == "jitter":
        data = ([mean] * 6 + [mean - 1, mean + 1]) * (ROWS // 8)
        Random(42017 + mean).shuffle(data)
    else:
        # The ordered and shuffled controls have the same histogram,
        # including both endpoints of the interval but not its center.
        motif = list(range(mean // 2, mean)) + list(range(mean + 1, 3 * mean // 2 + 1))
        data = motif * (ROWS // len(motif))
        if order == "shuffled":
            Random(43107 + mean).shuffle(data)
    require(len(data) == ROWS and min(data) > 0 and sum(data) == mean * ROWS
            and VISITS % sum(data) == 0, "incomplete restart traversal")
    return bytes(data)


def stdin(data):
    return data + pack("<I", VISITS // sum(data) * len(data))


def inner(acc, n, op):
    require(op in OPERATIONS, "unknown register loop")
    for k in range(n, 0, -1):
        acc = (acc * (33 if op == "mul" else 9) & MASK) ^ k
        acc = acc * 37 if op == "mul" else (acc << 7) | (acc >> 25)
        acc = (acc + k) & MASK
    return acc


@cache
def value(n, op):
    return inner(n, n, op)


def carried_checksum(data, passes, op, *, add=False):
    """Regenerate both carried variants without the assembled guest."""
    acc = len(data) + 4  # Initial EAX holds the successful read length.
    total = prefixes = 0
    for _ in range(passes):
        for n in data:
            if add:
                acc = (acc + n) & MASK
            acc = inner(acc, n, op)
            total += acc
            prefixes += total
    return pack("<QQ", total % (1 << 64), prefixes % (1 << 64))


def checksum(data, passes, op):
    # The second sum includes every prefix, so a permutation of the same
    # run lengths must also give the right order-sensitive result.
    total = prefixes = 0
    for n in data:
        total += value(n, op)
        prefixes += total
    prefixes = passes * prefixes + len(data) * total * (passes * (passes - 1) // 2)
    return pack("<QQ", passes * total % (1 << 64), prefixes % (1 << 64))


def instructions(mean):
    return START + INNER * VISITS + (HEADER + LATCH) * (VISITS // mean) + END


def cases():
    for mean, op, order in product(MEANS, BINARIES, ORDERS):
        data = fixture(mean, order)
        passes = VISITS // sum(data)
        if op in OPERATIONS:
            output = checksum(data, passes, op)
        else:
            output = bytes.fromhex(CARRIED_OUTPUTS[mean, op, order])
        yield dict(case=f"restart-{mean}-{op}-{order}", mean=mean, op=op, order=order,
                   visits=VISITS, runs=passes * ROWS, passes=passes, instructions=instructions(mean),
                   input_sha256=benchmark.sha(stdin(data)), expected_sha256=benchmark.sha(output))


@cache
def samples(mean, order):
    """Recover the sampled successors by locating each target inside a table pass."""
    data = fixture(mean, order)
    starts = list(accumulate((HEADER + INNER * n + LATCH for n in data), initial=0))
    passes = VISITS // sum(data)
    heads, inner, latches = [], [], []
    marked = windows = overlap = overlap_windows = 0
    previous = None
    regular = recurring = predictable = False
    targets = iter(sample_targets(instructions(mean)))
    require(next(targets, None) == (0, 0), "missing restart entry sample")
    for tick, (target, phase) in enumerate(targets, 1):
        turn, offset = divmod(target - START, starts[-1])
        require(0 <= turn < passes, "unexpected restart setup or exit sample")
        i = bisect_right(starts, offset) - 1
        pos = offset - starts[i] - HEADER
        if pos < 0:
            heads.append(i)
        elif pos < INNER * data[i]:
            visit, slot = divmod(pos, INNER)
            taken = visit + 1 < data[i]
            windows += slot < 4
            if recurring and tick - previous <= 512:
                overlap += 1
                overlap_windows += slot < 4
                marked += predictable and inner[-1] != taken
            # The PC must have taken its self edge at the preceding
            # sample of this block. Only a sampled exit starts a probe.
            if not taken and inner and inner[-1] and phase % 8 == 0:
                x, y = (data[(i + step) % len(data)] for step in (1, 2))
                recurring = previous is not None and tick - previous <= 512
                predictable = regular and abs(x - y) <= 1
                regular = abs(x - y) <= 1
                previous = tick
            inner.append(taken)
        else:
            latches.append(turn + 1 < passes or i + 1 < len(data))
    # The header never takes its error path. Its sole memory read uses
    # the page-aligned table. The first observation at each PC has no pair.
    lengths = [len(heads), len(inner), len(latches)]
    counts = dict(blocks=1 + sum(lengths), addresses=len(heads), regions=len({i // 4096 for i in heads}),
                  branch_pairs=sum(max(0, n - 1) for n in lengths), changes=transitions(inner) + transitions(latches))
    # One entry at the initial read, one entry and a load at every
    # header, and one entry at every latch. Round each term separately.
    base = 26 + 96 * len(heads) + 18 * len(latches)
    return counts, (base, len(inner), windows, overlap, overlap_windows, marked)


@cache
def recurrence(mean, order, op, arm):
    """Check full and overlapping work independently of the price table."""
    _, (base, visits, windows, overlap, overlap_windows, marked) = samples(mean, order)
    lengths = set(fixture(mean, order))
    require(min(lengths) >= 4 and max(lengths) * INNER <= 160 and max(lengths) + 2 <= 32,
            "restart fixture exceeds probe window")
    # Both MOV EAX,EAX and ADD EAX,ECX retain the dependency. A reset
    # overwrites EAX with a trip count. Check that this changes its low half.
    if op in OPERATIONS:
        require(lengths.isdisjoint(value(n, op) for n in lengths), "ambiguous register restart")
    if arm == "before" or op not in OPERATIONS:
        overlap = overlap_windows = 0
    extra = (8 if op.startswith("mul") else 4) * 4 - INNER

    def pressure(cost):
        return (128 * (1 + cost) + INNER // 2) // INNER

    return dict(periodic_changes=marked if arm == "current" else 0,
                excess_x4=extra * windows - (extra // 2) * overlap_windows,
                pressure_x128=base + (visits - overlap) * pressure(extra) + overlap * pressure(extra // 2))


def source_hash():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "changed restart assembly")
    return SOURCE_SHA256


def build(work):
    source_hash()
    obj = work / "restart.o"
    for op, digest in BINARIES.items():
        binary = work / op
        subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DMUL={int(op.startswith('mul'))}",
                        f"-DCARRY={int(op.endswith('-carry'))}", f"-DADD={int(op.endswith('-add'))}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == digest, f"different {op} restart binary")
    return {s["case"]: benchmark.Case(work / s["op"], stdin(fixture(s["mean"], s["order"])),
                                       s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    return loop_controls.identity(cases(), source_hash(), binaries_sha256=BINARIES.copy(),
                                  prior=(transfer.BEFORE_ALIGNMENT, transfer.BEFORE_ALIGNMENT_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        counts, _ = samples(spec["mean"], spec["order"])
        row = dict(spec, **counts, native_ns=native_ns)
        for arm, work in observations.items():
            # The model only charges changes outside the periodic subset.
            raw = {k: work[k] for k in counts}
            raw["changes"] += work["periodic_changes"]
            expected = recurrence(spec["mean"], spec["order"], spec["op"], arm)
            require(raw == counts and all(work[k] == v for k, v in expected.items())
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                  "write_evictions", "overlapped_divides", "load_delay_x4",
                                                  "bounded_hops", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected restart samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("periodic_changes", "pressure_x128", "excess_x4"):
                row[arm + "_" + field] = work[field]
        rows[spec["mean"], spec["op"], spec["order"]] = row

    def ratios(mean, op, a, b):
        return {arm: rows[mean, op, a][arm + "_ns"] / rows[mean, op, b][arm + "_ns"]
                for arm in ("native", "before", "current")}

    comparisons = [dict(mean=m, op=op, jitter_over_fixed=ratios(m, op, "jitter", "fixed"),
                        ordered_over_fixed=ratios(m, op, "ordered", "fixed"),
                        shuffled_over_fixed=ratios(m, op, "shuffled", "fixed"),
                        shuffled_over_ordered=ratios(m, op, "shuffled", "ordered"))
                   for m, op in product(MEANS, BINARIES)]
    def by_state(mean, op, order, variant, baseline=""):
        return {arm: rows[mean, op + variant, order][arm + "_ns"] / rows[mean, op + baseline, order][arm + "_ns"]
                for arm in ("native", "before", "current")}

    carry = [dict(mean=m, op=op, order=order, carry_over_reset=by_state(m, op, order, "-carry"),
                  add_over_reset=by_state(m, op, order, "-add"),
                  add_over_carry=by_state(m, op, order, "-add", "-carry"))
             for m, op, order in product(MEANS, OPERATIONS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, carry=carry)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
