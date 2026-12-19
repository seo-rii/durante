"""Compare two indexed reads through descending slots with shared or distinct tables."""
from functools import cache
from itertools import product
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "layered_reads.S"
ARCHIVE = model.HERE / "layered-reads.json.gz"
SOURCE_SHA256 = "1d755d30bfe3ee458cfc7bf8c0bf7c6bef88ed755047d3b9a4f65189e2f3439d"
BINARY_SHA256 = "845c6588595a2a36f86fe17cdcc6c991614166d0deb0b907f979c49336b284e4"
LAYOUTS = ("shared", "layered")
STEPS = (-8, -16)
WORDS = (1 << 13, 1 << 21)
ORDERS = ("linear", "random")
DEPTHS = 8
CAPACITY = DEPTHS * max(WORDS)
VISITS = CAPACITY // 2
# Four words per fill. Eight pointer slots. Each iteration executes
# 21 instructions to prepare the indices and eight to use them.
FILL_END = 36 + 5 * (CAPACITY // 4)
START = FILL_END + 3 + 5 * DEPTHS + 6
END = START + 29 * VISITS
INSTRUCTIONS = END + 14


def stdin(layout, step, words, order):
    return pack("<4I", words // 2 - 1, LAYOUTS.index(layout), STEPS.index(step), ORDERS.index(order))


def values(i, layout, words, order):
    """The initialized absolute word numbers at the two independently computed indices."""
    half = words // 2
    depth = i % DEPTHS
    base = depth * words if layout == "layered" else 0
    x = i + i // DEPTHS
    if order == "random":
        a, b = (x * 0x9e3779b1) % half, (x * 0x85ebca6b) % half
        return base + (a ^ (a >> 5)), base + half + (b ^ (b >> 7))
    return base + x % half, base + half + x % half


def answer(layout, words, order, visits=VISITS):
    # At each depth, 9*k+d permutes every power-of-two half. The
    # optional odd multiplies and right xor-shifts are also bijections.
    require(words >= 2 and not words & (words - 1) and visits > 0 and not visits % (DEPTHS * words // 2),
            "partial layered traversal")
    base = (DEPTHS - 1) * words if layout == "layered" else 0
    left = visits * (base + words // 2 - 1) // 2
    return pack("<4Q", left, left + visits * (words // 2), *values(visits - 1, layout, words, order))


@cache
def plan():
    fill, lookups = [], []
    for blocks, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 36 <= pos < FILL_END:
            fill.append((pos - 36) // 5)
        elif START <= pos < END:
            visit, offset = divmod(pos - START, 29)
            if offset >= 21:
                lookups.append((blocks, visit))
        else:
            require(pos == 0, "unexpected layered setup or exit sample")
    require(fill[-1] < CAPACITY // 4 - 1 and lookups[-1][1] < VISITS - 1, "sampled a loop exit")
    # The direct read is a pointer in one page. Its result supplies the
    # base for two indirect reads. Each conditional PC has its own slot.
    n = len(lookups)
    return dict(blocks=blocks, branch_pairs=len(fill) + n - 2, changes=0,
                addresses=n, indirect=2 * n), tuple(lookups)


@cache
def region_counts():
    # Initialization streams 16 bytes per five instructions. All eight
    # pointer slots are on the first page following the aligned table.
    writes = ((pos - 36) // 5 // 256 for pos in sample_positions(FILL_END) if pos >= 36)
    reads = (CAPACITY * 4 // 4096 for _ in plan()[1])
    return stream.region_counts(writes, reads)


@cache
def geometry(layout, words, order):
    """Describe sampled table positions separately from client observations."""
    pages, previous, distances = set(), {}, []
    for _, visit in plan()[1]:
        depth = visit % DEPTHS
        pair = values(visit, layout, words, order)
        pages.update(v // 1024 for v in pair)
        if depth in previous:
            distances.extend(4 * abs(a - b) for a, b in zip(pair, previous[depth]))
        previous[depth] = pair
    return dict(sampled_pages=len(pages), median_same_slot_gap_bytes=median(distances))


@cache
def delay(layout, words, order):
    """Replay the two page sequences and each index's own movement."""
    sets = [{} for _ in range(256)]
    previous = None
    moved = False
    distant = 0
    for tick, visit in plan()[1]:
        # Inputs put the two reads in disjoint, page-aligned halves.
        offsets = values(visit, "shared", words, order)
        base = (visit % DEPTHS) * words if layout == "layered" else 0
        changed = previous is not None and abs(base - previous[1]) >= 8192
        for lane, offset in enumerate(offsets):
            cold = loop_controls.new_page(sets, (base + offset) // 1024)
            if cold and changed and moved and tick - previous[0] <= 8:
                distant += abs(offset - previous[2][lane]) >= 8192
        previous, moved = (tick, base, offsets), changed
    return distant * 128  # 64 cycles * 16 units / eight instructions.


def cases():
    for layout, step, words, order in product(LAYOUTS, STEPS, WORDS, ORDERS):
        yield dict(case=f"{layout}{step}-{words}-{order}", layout=layout, slot_step=step, words=words, order=order,
                   active_bytes=4 * words * (DEPTHS if layout == "layered" else 1), visits=VISITS,
                   instructions=INSTRUCTIONS, input_sha256=benchmark.sha(stdin(layout, step, words, order)),
                   expected_sha256=benchmark.sha(answer(layout, words, order)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different layered-read assembly")


def build(work):
    check_source()
    binary = work / "layered-reads"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DCAPACITY={CAPACITY}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different layered-read binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["layout"], s["slot_step"], s["words"], s["order"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    target, _ = plan()
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        layout, step, words, order = spec["layout"], spec["slot_step"], spec["words"], spec["order"]
        row = dict(spec, **target, **geometry(layout, words, order), native_ns=native_ns)
        for arm, work in observations.items():
            pages = region_counts() if arm == "current" else dict(regions=1)
            require(all(work[k] == v for k, v in target.items()) and work["pressure_x128"] > 0
                    and all(work[k] == v for k, v in pages.items())
                    and not work.get("periodic_changes", 0)
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                 "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected layered-read samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_regions"] = work["regions"]
            row[arm + "_pressure_x128"] = work["pressure_x128"]
        row["load_delay_x4"] = observations["current"]["load_delay_x4"]
        row["write_evictions"] = observations["current"]["write_evictions"]
        require(row["load_delay_x4"] == delay(layout, words, order), f"{spec['case']}: wrong layered delay")
        rows[layout, step, words, order] = row

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(layout=layout, slot_step=s, words=w,
                        random_over_linear=ratio((layout, s, w, "random"), (layout, s, w, "linear")))
                   for layout, s, w in product(LAYOUTS, STEPS, WORDS)]
    layouts = [dict(slot_step=s, words=w, order=o,
                    layered_over_shared=ratio(("layered", s, w, o), ("shared", s, w, o)))
               for s, w, o in product(STEPS, WORDS, ORDERS)]
    steps = [dict(layout=layout, words=w, order=o, step16_over_step8=ratio((layout, -16, w, o), (layout, -8, w, o)))
             for layout, w, o in product(LAYOUTS, WORDS, ORDERS)]
    footprints = [dict(layout=layout, slot_step=s, order=o,
                       large_over_small=ratio((layout, s, WORDS[1], o), (layout, s, WORDS[0], o)))
                  for layout, s, o in product(LAYOUTS, STEPS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, layouts=layouts,
                                    steps=steps, footprints=footprints)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
