"""Cross a single changing fork with a fixed four-trip maximum scan."""
from functools import cache
from itertools import product
from random import Random
from struct import pack, pack_into
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "single_fork.S"
ARCHIVE = model.HERE / "single-fork.json.gz"
SOURCE_SHA256 = "705194b10ff243e546e47cd347d474a0a647519cc3f3d50e39b8ef60fdb4f76b"
BINARY_SHA256 = "148f208545965cac60e5913f56ac21849be8d1f0123ddafb092520d93c8e04a0"
BEFORE = (transfer.BEFORE_INTERVALS, transfer.BEFORE_INTERVALS_CLIENT)
FORMS = ("register", "disjoint", "alias")
ORDERS = ("regular", "outside", "long", "shuffled")
ROWS, ROUNDS = 1 << 16, 32
VISITS = ROWS * ROUNDS
# Setup, four self-loop blocks, the parity test, one arm and the latch.
WIDTH = 3 + 4 * 9 + 2 + 3 + 4
INSTRUCTIONS = 21 + WIDTH * VISITS + 15


@cache
def fixture(order):
    # Eight blocks per row. Runs of four give a 64-block period and
    # runs of eight place the same test just outside that window.
    run = {"regular": 4, "outside": 8, "long": 1024, "shuffled": 1}[order]
    flags = bytearray([0] * run + [1] * run) * (ROWS // (2 * run))
    if order == "shuffled":
        Random(258493).shuffle(flags)
    table = bytearray(16 * ROWS)
    ranks, sums = [0, 0], [0, 0]
    carried = 0
    for i, odd in enumerate(flags):
        # Preserve the complete row multiset. CMOV accepts exactly
        # the first and third words in every order.
        base = 16 * ranks[odd]
        ranks[odd] += 1
        maximum = base + 8 + odd
        pack_into("<4I", table, 16 * i, base + 4, base + 2, maximum, base + 6)
        sums[odd] += maximum + ROWS - i
        carried += 2 * (base + 4 + maximum)
    # The countdown continues across passes. Only an aliased store
    # feeds the sum back to the next inner iteration.
    offset = ROWS * ROUNDS * (ROUNDS - 1) // 2
    totals = [ROUNDS * x + count * offset for x, count in zip(sums, ranks)]
    answers = {form: benchmark.sha(pack("<QQI", *totals, (ROUNDS * carried & 0xffffffff)
                                         if form == "alias" else maximum)) for form in FORMS}
    return bytes(table), bytes(flags), answers


def stdin(form, order):
    return pack("<BB4094x", 64 if form == "disjoint" else 0, form != "register") + fixture(order)[0]


@cache
def _spec(form, order):
    _, flags, answers = fixture(order)
    flips = ROUNDS * transitions(flags) + (ROUNDS - 1) * (flags[0] != flags[-1])
    return dict(case=f"{form}-{order}", form=form, order=order, visits=VISITS, instructions=INSTRUCTIONS,
                block_period=8 * (flags + flags).find(flags, 1), taken=flags.count(1) * ROUNDS, transitions=flips,
                input_sha256=benchmark.sha(stdin(form, order)), expected_sha256=answers[form])


def cases():
    for form, order in product(FORMS, ORDERS):
        yield _spec(form, order).copy()


@cache
def sample_plan():
    """Map instruction ordinals to three conditional sites and the first read."""
    inner, fork, latch, pages = [], [], [], set()
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        visit, pos = divmod(target - 21, WIDTH)
        if not 0 <= visit < VISITS:
            continue
        row = visit % ROWS
        if 3 <= pos < 39:
            inner.append((pos - 3) // 9 != 3)
            pages.add(row // 256)
        elif 39 <= pos < 41:
            fork.append(row)
        elif pos >= 44:
            latch.append(visit != VISITS - 1)
    pairs = sum(max(0, len(edge) - 1) for edge in (inner, fork, latch))
    fixed = dict(blocks=blocks, addresses=len(inner), regions=len(pages), branch_pairs=pairs)
    return fixed, transitions(inner) + transitions(latch), fork


def samples(spec):
    fixed, stable, fork = sample_plan()
    flags = fixture(spec["order"])[1]
    return dict(fixed, changes=stable + transitions(flags[i] for i in fork))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different single-fork assembly")


def build(work):
    check_source()
    binary = work / "single-fork"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different single-fork binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["form"], s["order"]), s["expected_sha256"], INSTRUCTIONS)
            for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        target = samples(spec)
        row = dict(spec, **target, native_ns=native_ns, fork_changes=target["changes"] - sample_plan()[1])
        for arm, work in observations.items():
            raw = {k: work[k] for k in target}
            raw["changes"] += work["periodic_changes"]
            require(raw == target and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected single-fork samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("periodic_changes", "pressure_x128", "excess_x4"):
                row[arm + "_" + key] = work[key]
        rows[spec["form"], spec["order"]] = row

    def ratios(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(form=f, **{"shuffled_over_" + o: ratios((f, "shuffled"), (f, o)) for o in ORDERS[:-1]})
                   for f in FORMS]
    dependencies = [dict(order=o, alias_over_disjoint=ratios(("alias", o), ("disjoint", o))) for o in ORDERS]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, dependencies=dependencies)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
