"""Compare steady and shuffled read/branch pairs with identical conditional latches."""
from functools import cache
from random import Random
from struct import pack, pack_into
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "steady_scan.S"
ARCHIVE = model.HERE / "steady-scan.json.gz"
SOURCE_SHA256 = "9e2edbb44afcdd3bfddde03c4f31b1939f42e1e70aa91f19fb986495f945509e"
BINARIES = {"4": "a5d62d25bcd44f98da3cd421b2af94021c2ca33f5cde990d684faa89f196e135",
            "32": "976489a25dd9d4269171edc28aabb7ae72634ed6822ac6493f20a7d23065b245"}
BEFORE = (transfer.BEFORE_INTERVALS, transfer.BEFORE_INTERVALS_CLIENT)
ROWS, ROUNDS, GROUP = 1 << 15, 512, 256
ORDERS = ("fallthrough", "taken", "biased-runs", "biased-random", "balanced-runs", "balanced-random")
# Head and latch, then one terminal sum/jump and a group back edge.
CHUNK = 6 * GROUP + 2 + 3
PASS = 4 + (ROWS // GROUP) * CHUNK + 2
INSTRUCTIONS = 10 + ROUNDS * PASS + 12


@cache
def fixture(stride, order):
    """Change only the sign bits at a given stride. Runs are group-aligned before shuffling."""
    if order in ("fallthrough", "taken"):
        flags = bytes([int(order == "taken")]) * ROWS
    else:
        period = 32 if order.startswith("biased") else 2
        flags = (b"\1" * ((period - 1) * GROUP) + bytes(GROUP)) * (ROWS // (period * GROUP))
        if order.endswith("-random"):
            mixed = bytearray(flags)
            Random(47831).shuffle(mixed)
            flags = bytes(mixed)
    raw = bytearray(stride * ROWS)
    sums = [0, 0]
    for i, sign in enumerate(flags):
        word = (sign << 31) | (i + 1)
        pack_into("<I", raw, i * stride, word)
        if (i + 1) % GROUP == 0:
            sums[sign] += word
    return bytes(raw), flags, benchmark.sha(pack("<QQ", *(s * ROUNDS for s in sums)))


def cases():
    for stride in map(int, BINARIES):
        for order in ORDERS:
            raw, flags, answer = fixture(stride, order)
            yield dict(case=f"s{stride}-{order}", stride=stride, order=order, visits=ROWS * ROUNDS,
                       taken=flags.count(1) * ROUNDS, instructions=INSTRUCTIONS,
                       transitions=transitions(flags) * ROUNDS + (flags[0] != flags[-1]) * (ROUNDS - 1),
                       input_sha256=benchmark.sha(raw), expected_sha256=answer)


@cache
def sample_plan():
    """Map each sampled conditional to its visit, including both outer back edges."""
    heads, latches, groups, passes = [], [], [], []
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        turn, pos = divmod(target - 10, PASS)
        if not 0 <= turn < ROUNDS or pos < 4:
            continue
        group, offset = divmod(pos - 4, CHUNK)
        if group == ROWS // GROUP:
            passes.append(turn + 1 < ROUNDS)
        elif offset >= CHUNK - 3:
            groups.append(group + 1 < ROWS // GROUP)
        elif offset < 6 * GROUP:
            i, slot = divmod(offset, 6)
            (heads if slot < 3 else latches).append(group * GROUP + i)
    return blocks, heads, latches, groups, passes


def samples(spec):
    stride = spec["stride"]
    flags = fixture(stride, spec["order"])[1]
    blocks, heads, latches, groups, passes = sample_plan()
    # Each side returns to the same head, but the two latch histories are separate.
    sides = ([], [])
    for i in latches:
        sides[flags[i]].append((i + 1) % GROUP != 0)
    histories = ([flags[i] for i in heads], *sides, groups, passes)
    return dict(blocks=blocks, addresses=len(heads), regions=len({i * stride // 4096 for i in heads}),
                branch_pairs=sum(max(0, len(h) - 1) for h in histories),
                changes=sum(map(transitions, histories)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different steady scan assembly")


def build(work):
    check_source()
    files = {}
    for stride, digest in BINARIES.items():
        binary = work / f"steady-{stride}"
        obj = binary.with_suffix(".o")
        subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DGROUP={GROUP}",
                        f"-DSTRIDE={stride}", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == digest, "different steady scan binary")
        files[int(stride)] = binary
    return {s["case"]: benchmark.Case(files[s["stride"]], fixture(s["stride"], s["order"])[0],
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARIES.copy(), prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        target = samples(spec)
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            raw = {k: work[k] for k in target}
            raw["changes"] += work["periodic_changes"]
            require(raw == target and not any(work[k] for k in (
                "serial_pairs", "parallel_pairs", "divides", "overlapped_divides", "indirect",
                "excess_x4", "write_evictions", "load_delay_x4", *model.native.REP_LOCALITY)),
                f"{spec['case']}: unexpected steady scan samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_periodic_changes"] = work["periodic_changes"]
            row[arm + "_pressure_x128"] = work["pressure_x128"]
        rows[spec["case"]] = row

    comparisons = []
    for stride in BINARIES:
        for base, control in (("taken", "fallthrough"), ("biased-random", "biased-runs"),
                              ("balanced-random", "balanced-runs")):
            a, b = f"s{stride}-{base}", f"s{stride}-{control}"
            ratios = {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}
            comparisons.append(dict(numerator=a, denominator=b, ratios=ratios))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
