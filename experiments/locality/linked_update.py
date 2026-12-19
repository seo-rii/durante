"""Compare two dependent reads and a link update across an empty call."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "linked_update.S"
ARCHIVE = model.HERE / "linked-update.json.gz"
SOURCE_SHA256 = "4b1ad5e11f81fd6f444d5b8d8bfb0278fde174a864111a1b7dde6b87dd07d243"
BINARY_SHA256 = "e0533a4ee32888a9fde1051551dfd79eae2321bee61d7e472a390b562c904a79"
FORMS = ("update", "reload", "shadow")
ORDERS = {"linear": (1, 1), "mixed": (0x9E3779C1, 0x6A09E621)}
BITS = (10, 17, 20)
CAPACITY = 1 << max(BITS)
START = 29 + 4 * (64 * CAPACITY // 4096)


def stdin(form, bits, order):
    return pack("<4I", FORMS.index(form), bits, *ORDERS[order])


@cache
def output(form, bits, order):
    # x[0] = 0. The odd increment and multiplier congruent to one mod
    # four give a full cycle. Every x[2i+1] is odd, so the sum over a
    # complete walk is (nodes/2)^2. Subtract the skipped suffix in reverse.
    nodes = 1 << bits
    mul, add = ORDERS[order]
    require(mul % 4 == 1 and add % 2 == 1, "not a full cycle")
    inverse = pow(mul, -1, nodes)
    removed = (nodes // 2) ** 2
    stop = 0
    for i in range(nodes // 64):
        stop = (stop - add) * inverse % nodes
        if i % 2 == 0:
            removed -= stop

    def slots(successor, replacement):
        return (successor, replacement) if form == "shadow" else (replacement, 0)

    first = slots(add % nodes, (add * mul + add) % nodes)
    last = slots((stop - add) * inverse % nodes, stop)
    untouched = ((stop * mul + add) % nodes, 0)
    words = (removed * (CAPACITY // nodes), stop, *first, *last, *untouched)
    return pack("<8Q", *(64 * x for x in words))


def span(nodes):
    # Per pass: reset, initialize every node, dispatch, then call and
    # return once per pair (4+1+6). Jump to a two-instruction outer latch.
    return 3 + 12 * nodes + 3 + 11 * (63 * nodes // 128) + 3


def instructions(bits):
    nodes = 1 << bits
    return START + (CAPACITY // nodes) * span(nodes) + 32


def cases():
    for bits, order, form in product(BITS, ORDERS, FORMS):
        yield dict(case=f"{form}-{bits}-{order}", form=form, bits=bits, order=order,
                   active_bytes=64 << bits, passes=CAPACITY >> bits, updates=63 * CAPACITY // 128,
                   instructions=instructions(bits), input_sha256=benchmark.sha(stdin(form, bits, order)),
                   expected_sha256=benchmark.sha(output(form, bits, order)))


@cache
def plan(bits):
    """Locate the four conditional branches and the two blocks around each call."""
    nodes = 1 << bits
    passes = CAPACITY // nodes
    touch, fill, walk, finish = [], [], [], []
    heads = []
    for blocks, pos in enumerate(sample_positions(instructions(bits)), 1):
        if 29 <= pos < START:
            touch.append(pos < START - 4)
            continue
        turn, step = divmod(pos - START, span(nodes))
        if not 0 <= turn < passes:
            require(pos == 0, "unexpected setup or output sample")
        elif 3 <= step < 3 + 12 * nodes:
            fill.append((step - 3) // 12 != nodes - 1)
        elif 6 + 12 * nodes <= step < span(nodes) - 3:
            visit, offset = divmod(step - 6 - 12 * nodes, 11)
            if offset < 4:
                heads.append(visit)
            elif offset > 4:
                walk.append(visit + 1 < 63 * nodes // 128)
        elif step >= span(nodes) - 2:
            finish.append(turn + 1 < passes)
    edges = touch, fill, walk, finish
    return dict(blocks=blocks, branch_pairs=sum(max(0, len(x) - 1) for x in edges),
                changes=sum(map(transitions, edges))), tuple(heads), len(walk)


@cache
def delay(bits, order):
    """Recover sampled pointer offsets without reading the measured counters."""
    mul, add = ORDERS[order]
    nodes = 1 << bits
    pages = [{} for _ in range(64)]
    total = 0
    for visit in plan(bits)[1]:
        # At the start of visit k the guest has taken 2*k steps. The
        # original cycle is intact ahead of the cursor even after a pop.
        # Reduce the geometric sum modulo nodes *after* exact division.
        if mul == 1:
            i = (2 * visit * add) % nodes
        else:
            step = pow(mul, 2 * visit, nodes * (mul - 1))
            i = ((step - 1) // (mul - 1) * add) % nodes
        j = (i * mul + add) % nodes
        n = sum(loop_controls.new_page(pages, k // 64) for k in (i, j))
        gap = abs(j - i) * 64
        cycles = max((cost for distance, cost in ((65, 4), (32768, 8), (524288, 16), (4194304, 32),
                                                  (8388608, 128), (16777216, 256)) if gap >= distance), default=0)
        total += n * cycles * 4  # 16 units per cycle divided by the four instructions through CALL.
    return total


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different linked-update assembly")


def build(work):
    check_source()
    binary = work / "linked-update"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DBITS={max(BITS)}", f"-DCAPACITY={CAPACITY}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different linked-update binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["form"], s["bits"], s["order"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        form, bits, order = spec["form"], spec["bits"], spec["order"]
        target, visits, tails = plan(bits)
        heads = len(visits)
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and work["pressure_x128"] > 0 and not work["divides"],
                    f"{spec['case']}: unexpected linked-update samples")
        old, new = observations["before"], observations["current"]
        require(old["indirect"] == heads and old["addresses"] == heads + (tails if form == "reload" else 0)
                and not old["serial_pairs"] and not old["parallel_pairs"], "unexpected baseline link counts")
        require(new["load_delay_x4"] == delay(bits, order), f"{spec['case']}: wrong linked delay")
        fields = ("addresses", "regions", "indirect", "serial_pairs", "serial_far", "pressure_x128")
        rows[form, bits, order] = dict(
            spec, **target, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
            current_ns=model.estimate_ns(new, prices), sampled_calls=heads, sampled_latches=tails,
            load_delay_x4=new["load_delay_x4"],
            **{f"{arm}_{k}": work[k] for arm, work in observations.items() for k in fields})

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(form=f, bits=b, mixed_over_linear=ratio((f, b, "mixed"), (f, b, "linear")))
                   for f, b in product(FORMS, BITS)]
    matched = [dict(bits=b, order=o, reload_over_update=ratio(("reload", b, o), ("update", b, o)),
                    update_over_shadow=ratio(("update", b, o), ("shadow", b, o))) for b, o in product(BITS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
