"""Compare conditional minimum updates across two short basic blocks."""
from bisect import bisect_right
from functools import cache
from itertools import accumulate
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "split_scan.S"
ARCHIVE = model.HERE / "split-scan.json.gz"
SOURCE_SHA256 = "defd245a46575a6138aa61184c7c1bbdd7a869783c220efadcb9b9f984b89db3"
BINARY_SHA256 = "2b2ccba06fe9bd20e933efdcee7bf4d0bde2eba34f1a941a1387a9d9255a3b54"
BEFORE = (transfer.BEFORE_INTERVALS, transfer.BEFORE_INTERVALS_CLIENT)
ROWS, ROUNDS = 4096, 2560
SENTINEL = 0xffffffff
# The assembly dispatch table uses this order. Steps are in bytes.
STEPS = {"indexed": (-4, -4), "alias": (-4, -4), "neighbor": (-4, -4),
         "backward": (-4, -4), "forward": (4, 4), "opposed": (4, -4),
         "fixed-source": (0, -4), "fixed-cost": (-4, 0), "separate": (-4, -4)}
INDEXED = ("indexed", "alias", "neighbor")


def positions(form, rows):
    def index(step, i):
        return rows - 1 - i if step < 0 else i if step else 0

    a, b = STEPS[form]
    for i in range(rows):
        cost = rows + index(b, i)
        src = cost + (form == "neighbor") if form in ("alias", "neighbor") else index(a, i)
        yield src, cost


@cache
def fixture(form, pattern):
    skipped = bytearray([int(pattern == "skip")]) * ROWS
    if pattern == "mixed":
        skipped[::2] = b"\1" * (ROWS // 2)
        Random(357031).shuffle(skipped)
    source = [SENTINEL if skip else (257 * i + 37) % 65521 for i, skip in enumerate(skipped)]
    cost = [(1031 * i + 48031) % 100003 for i in range(ROWS)]
    words = source + cost + [0] * ROWS
    fmt = f"<{len(words)}I"
    data = pack("<I4092x", tuple(STEPS).index(form)) + pack(fmt, *words)
    # One pass reaches a fixed point. For the neighbor walk the next
    # higher cost was already relaxed, starting with a zero boundary.
    active = bytearray()
    for src, dst in positions(form, ROWS):
        active.append(words[src] != SENTINEL)
        if active[-1]:
            words[dst + (ROWS if form == "separate" else 0)] = min(words[dst], words[src] + 7)
    return data, bytes(active), benchmark.sha(pack(fmt, *words))


@cache
def plan(form, pattern):
    """Resolve sampled PCs, outcomes and read pages from the guest instruction order."""
    active = fixture(form, pattern)[1]
    # The indexed form advances one pointer, the stepped form two.
    # The update always adds five instructions to the skipped path.
    skip = 6 if form in INDEXED else 7
    offsets = list(accumulate((skip + 5 * a for a in active), initial=0))
    # Four dispatch instructions, a jump from the final arm and the
    # two-instruction outer latch. Prologue and write/exit cost 25 + 10.
    span = 4 + offsets[-1] + 3
    instructions = 25 + ROUNDS * span + 10
    cursors = list(positions(form, ROWS))
    head, update, bypass, latch = [], [], [], []
    pages = set()
    for blocks, target in enumerate(sample_positions(instructions), 1):
        turn, pos = divmod(target - 25, span)
        if not 0 <= turn < ROUNDS or pos < 4 or pos == span - 3:
            continue
        if pos >= span - 2:
            latch.append(turn != ROUNDS - 1)
            continue
        i = bisect_right(offsets, pos - 4) - 1
        src, dst = cursors[i]
        if pos - 4 < offsets[i] + 3:
            head.append(not active[i])
            pages.add(src // 1024)
        elif active[i]:
            update.append(i != ROWS - 1)
            pages.add(dst // 1024)
        else:
            bypass.append(i != ROWS - 1)
    edges = (head, update, bypass, latch)
    samples = dict(blocks=blocks, addresses=len(head) + len(update), regions=len(pages),
                   branch_pairs=sum(max(0, len(x) - 1) for x in edges), changes=sum(map(transitions, edges)))
    return instructions, samples


def cases():
    for form, (a, b) in STEPS.items():
        patterns = ["update"]
        if form in ("indexed", "backward"):
            patterns.append("mixed")
        if form == "indexed":
            patterns.append("skip")
        for pattern in patterns:
            payload, active, answer = fixture(form, pattern)
            yield dict(case=f"{form}-{pattern}", form=form, pattern=pattern, source_step=a, cost_step=b,
                       visits=ROWS * ROUNDS, updates=sum(active) * ROUNDS, instructions=plan(form, pattern)[0],
                       input_sha256=benchmark.sha(payload), expected_sha256=answer)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different split-scan assembly")


def build(work):
    check_source()
    binary = work / "split-scan"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different split-scan binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["form"], s["pattern"])[0],
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        form, pattern = spec["form"], spec["pattern"]
        target = plan(form, pattern)[1]
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            raw = {k: work[k] for k in target}
            raw["changes"] += work["periodic_changes"]
            require(raw == target and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                                "indirect", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected split-scan samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("load_delay_x4", "pressure_x128", "periodic_changes"):
                row[arm + "_" + key] = work[key]
        rows[form, pattern] = row

    comparisons = []
    for (form, pattern), row in rows.items():
        # Only compare like-for-like instruction counts and branch populations.
        reference = "indexed" if form in INDEXED else "backward"
        if form != reference:
            base = rows[reference, pattern]
            ratios = {arm: row[arm + "_ns"] / base[arm + "_ns"] for arm in ("native", "before", "current")}
            comparisons.append(dict(case=row["case"], reference=base["case"], relative=ratios))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
