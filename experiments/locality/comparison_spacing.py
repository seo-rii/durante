"""Keep work and branch outcomes fixed while varying the comparison stride.

Each consecutive group of strides visits the same number of pages. Report
the ratio of the slowest to fastest run within the group, separately for
a constant outcome and a balanced shuffle. No times enter the counter test.
"""
from functools import cache
from itertools import product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "comparison_spacing.S"
ARCHIVE = model.HERE / "comparison-spacing.json.gz"
SOURCE_SHA256 = "ae4a621ba8d64dce1d6985a8b82c774a66dc8d25325e2771c59f3513daf7224a"
BINARY_SHA256 = "a70ade9388343fbcb337fdd53d40062c4740ece42e786fa20959bff2be9b35d4"
BEFORE = ("ad6e2d78f1890dd2b353b75a6f2f82828cc914e1",
          "1b0f3c0218043a6670d47369ca10f20000a7452bdeb5241e70acf9eab6889d83")
ROWS, ROUNDS, PAGES = 65536, 64, 2048
GROUPS = ((7, (61, 63, 64, 65)), (9, (61, 63, 64, 65)), (16, (61, 63, 64, 65)),
          (32, (61, 63, 64, 65)), (16, (127, 128, 129)), (64, (31, 32)))
ORDERS = ("fixed", "shuffle")
START = 14 + 5 * PAGES
# Two setup instructions, key (5), comparison (3), arm (2), latch (4),
# and two instructions to close each pass.
SPAN = ROWS * 14 + 4
INSTRUCTIONS = START + ROUNDS * SPAN + 12


@cache
def flags(order):
    require(order in ORDERS, "unexpected comparison order")
    bits = [0] * ROWS
    if order == "shuffle":
        bits[1::2] = [1] * (ROWS // 2)
        Random(20261215).shuffle(bits)
    other = ROUNDS * sum(i for i, b in enumerate(bits, 1) if b)
    other += sum(bits) * ROWS * ROUNDS * (ROUNDS - 1) // 2
    visits = ROWS * ROUNDS
    same = visits * (visits + 1) // 2 - other
    return bytes(bits), benchmark.sha(pack("<QQ", same, other))


def stdin(pages, step, order):
    require(pages > 1 and step > 0 and (pages - 1) * step < PAGES, "page outside arena")
    # The low 32 bits select the page. The high 32 bits supply the
    # expected key or a key differing by one bit for the opposite arm.
    offsets = (i % pages * step for i in range(ROWS))
    return pack(f"<{ROWS}Q", *(((page ^ bit) << 32) | (page << 12)
                               for page, bit in zip(offsets, flags(order)[0], strict=True)))


@cache
def input_sha256(pages, step, order):
    return benchmark.sha(stdin(pages, step, order))


def cases():
    for pages, steps in GROUPS:
        for step, order in product(steps, ORDERS):
            yield dict(case=f"{pages}x{step}/{order}", pages=pages, step=step, order=order,
                       instructions=INSTRUCTIONS, input_sha256=input_sha256(pages, step, order),
                       expected_sha256=flags(order)[1])


@cache
def samples():
    """Recover the index of every comparison sampled inside the loop."""
    keys = arms = latches = 0
    probes, outside = [], []
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        turn, phase = divmod(target - START, SPAN)
        i, offset = divmod(phase - 2, 14)
        if not 0 <= turn < ROUNDS or not 0 <= i < ROWS:
            outside.append(target)
        elif offset < 5:
            keys += 1
        elif offset < 8:
            probes.append(i)
        elif offset < 10:
            arms += 1
        else:
            require(i + 1 < ROWS, "unexpected final latch")
            latches += 1
    require(outside == [0, 4096, 7680, START + 59 * SPAN], "different comparison setup samples")
    # The initial syscall block and first write each take 26 units.
    # A second isolated page-stride store reaches the pressure cap.
    # The last setup sample is a two-instruction pass entry.
    base = 26 + 26 + 2048 + 64 + 77 * keys + 128 * len(probes) + 64 * arms + 32 * latches
    counts = dict(blocks=blocks, addresses=keys, regions=8 * ROWS // 4096,
                  branch_pairs=1 + (len(probes) - 1) + (latches - 1))
    return counts, base, tuple(probes)


def expected(spec, *, previous):
    counts, pressure, probes = samples()
    seen = loop_controls.ComparisonPages(previous=previous)
    bits = flags(spec["order"])[0]
    prior = outcome = None
    streak = delay = changes = 0
    was_far = False
    for i in probes:
        page = i % spec["pages"] * spec["step"]
        cold = seen.insert(page)
        distance = 0 if prior is None else abs(page - prior)
        far = distance >= 8
        # A stable outcome hides a hit only after sixteen repeats.
        wait = far and was_far and (cold or streak < 16)
        if wait:
            pressure += 2048 - 128
            if cold and distance >= 128:
                cycles = 128 if distance >= 1024 else 64 if distance >= 256 else 32
                delay += (16 * (cycles - 16) + 1) // 3
        if outcome is not None and bits[i] != outcome:
            changes += 1
            if wait:
                delay += 48
            else:
                pressure += 1536
        streak = streak + 1 if outcome == bits[i] else 0
        prior, outcome, was_far = page, bits[i], far
    return dict(counts, changes=changes, pressure_x128=pressure, load_delay_x4=delay)


def build(work):
    identity()
    obj, binary = work / "main.o", work / "spacing"
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DPAGES={PAGES}",
                    SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different comparison spacing binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["pages"], s["step"], s["order"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different comparison spacing assembly")
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        name = spec["case"]
        row = dict(spec, native_ns=native_ns)
        for arm, work in observations.items():
            target = expected(spec, previous=arm == "before")
            require(all(work[k] == v for k, v in target.items()) and not any(
                work[k] for k in ("periodic_changes", "indirect", "divides", "excess_x4", "serial_pairs",
                                  "parallel_pairs", "write_evictions", *model.native.REP_LOCALITY)),
                f"{name}: different comparison samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
        rows[spec["pages"], spec["step"], spec["order"]] = row
    ratios = []
    for pages, steps in GROUPS:
        for order in ORDERS:
            spread = dict(pages=pages, steps=steps, order=order)
            for arm in ("native", "before", "current"):
                values = [rows[pages, s, order][arm + "_ns"] for s in steps]
                spread[arm] = max(values) / min(values)
            ratios.append(spread)
    worst = {arm: max(r[arm] for r in ratios) for arm in ("native", "before", "current")}
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    ratios=ratios, worst_ratios=worst)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
