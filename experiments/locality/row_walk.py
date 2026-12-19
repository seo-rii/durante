"""Follow a multiplied row index in a self-loop and across a separate latch."""
from array import array
from functools import cache
from itertools import product
from random import Random
from struct import pack, pack_into
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "row_walk.S"
ARCHIVE = model.HERE / "row-walk.json.gz"
SOURCE_SHA256 = "17fc9de71a4c83baf98d9a66174ee77a30809da8d88631cc50ae9834ab957d83"
BINARY_SHA256 = "85ec6b570029f20a71acd4ef45bd4e37f9518d20377a33907744e211e79e80e3"
BEFORE = (transfer.BEFORE_INTERVALS, transfer.BEFORE_INTERVALS_CLIENT)
FORMS = ("direct", "split")
WIDTHS = (4, 16)
ORDERS = ("linear", "shuffled", "hot")
ROWS, VISITS = 1 << 19, (1 << 23) + 17
FILL = 19 + 4 * (64 * ROWS // 4096) + 5
START = FILL + 7 * ROWS + 5
INSTRUCTIONS = START + 8 * VISITS + 14


@cache
def ring(order):
    """The hot ring changes only one link of the larger shuffled ring."""
    if order == "hot":
        sequence, links = ring("shuffled")
        sequence, links = sequence[:64], bytearray(links)
        pack_into("<I", links, 4 * sequence[-1], sequence[0])
        return sequence, bytes(links)
    sequence = array("I", range(ROWS))
    if order == "shuffled":
        Random(902419).shuffle(sequence)
    links = bytearray(4 * ROWS)
    for i, row in enumerate(sequence):
        pack_into("<I", links, 4 * row, sequence[(i + 1) % len(sequence)])
    return sequence, bytes(links)


def stdin(form, width, order):
    sequence, links = ring(order)
    return pack("<III4084x", FORMS.index(form), width, sequence[0]) + links


@cache
def answer(order, visits=VISITS):
    # A full traversal ends at the starting row. Each new traversal
    # increases all its prefixes by the sum of one more complete ring.
    sequence = ring(order)[0]
    size = len(sequence)
    rounds, tail = divmod(visits, size)
    total = prefixes = 0
    if rounds:
        for i in range(1, size + 1):
            total += sequence[i % size]
            prefixes += total
        prefixes = prefixes * rounds + size * total * rounds * (rounds - 1) // 2
        total *= rounds
    for i in range(1, tail + 1):
        total += sequence[i]
        prefixes += total
    return pack("<QQQ", sequence[tail], total, prefixes % 2**64)


@cache
def plan(form):
    """Only the input links during fill supply directly visible addresses."""
    pages, reads = set(), []
    addresses = 0
    for blocks, position in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 19 <= position < FILL - 5:
            require(position < FILL - 9, "sampled page-touch exit")
        elif FILL <= position < START - 5:
            row = (position - FILL) // 7
            require(row < ROWS - 1, "sampled fill exit")
            addresses += 1
            pages.add(row // 1024)
        elif START <= position < INSTRUCTIONS - 14:
            visit, offset = divmod(position - START, 8)
            require(visit < VISITS - 1, "sampled walk exit")
            if form == "direct" or offset < 5:
                reads.append(visit)
        else:
            require(position == 0, "unexpected setup or output sample")
    # Each non-initial sample is conditional. The touch, fill and
    # walk loops each have one first visit, as does the split latch.
    fixed = dict(blocks=blocks, branch_pairs=blocks - 4 - (form == "split"), changes=0,
                 regions=len(pages), addresses=addresses)
    return fixed, tuple(reads)


@cache
def _spec(form, width, order):
    sequence = ring(order)[0]
    reads = plan(form)[1]
    size = len(sequence)
    step = 4 * width
    shifts = [step * abs(sequence[(i + 1) % size] - sequence[i % size]) for i in reads]
    pages = {sequence[i % size] * step // 4096 for i in reads}
    return dict(case=f"{form}-{width}-{order}", form=form, order=order, width=width, active_rows=size,
                sampled_row_pages=len(pages),
                table_bytes=step * ROWS, visits=VISITS, instructions=INSTRUCTIONS, row_samples=len(reads),
                hops_64b=sum(d >= 64 for d in shifts), hops_4mib=sum(d >= 4 << 20 for d in shifts),
                input_sha256=benchmark.sha(stdin(form, width, order)), expected_sha256=benchmark.sha(answer(order)))


def cases():
    for key in product(FORMS, WIDTHS, ORDERS):
        yield _spec(*key).copy()


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different row-walk assembly")


def build(work):
    check_source()
    binary = work / "row-walk"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different row-walk binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["form"], s["width"], s["order"]),
                                      s["expected_sha256"], INSTRUCTIONS) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, baseline = {}, {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        form, width, order = spec["form"], spec["width"], spec["order"]
        target = plan(form)[0]
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            require(all(work[k] == v for k, v in target.items()) and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "periodic_changes", "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected row-walk samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("load_delay_x4", "pressure_x128", "excess_x4"):
                row[arm + "_" + key] = work[key]
        # With no multiplied-address observation the old arm sees the
        # width during setup but cannot distinguish any of the rings.
        old = observations["before"]
        require(not old["load_delay_x4"] and baseline.setdefault((form, width), old) == old,
                "unexpected baseline row dependence")
        rows[form, width, order] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(form=f, width=w,
                        shuffled_over_linear=ratio((f, w, "shuffled"), (f, w, "linear")),
                        shuffled_over_hot=ratio((f, w, "shuffled"), (f, w, "hot")),
                        hot_over_linear=ratio((f, w, "hot"), (f, w, "linear")))
                   for f, w in product(FORMS, WIDTHS)]
    widths = [dict(form=f, order=o, wide_over_narrow=ratio((f, 16, o), (f, 4, o)))
              for f, o in product(FORMS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, widths=widths)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
