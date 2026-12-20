"""Compare the origins of equal row displacements at matched work.

Each chain crosses eight bands. Every internal hop has its own signed
displacement. Only the link from the last band to the next start varies.
"""
from array import array
from functools import cache
from itertools import product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "row_motion.S"
ARCHIVE = model.HERE / "row-motion.json.gz"
SOURCE_SHA256 = "cf7e4fb08c7d54fa373fc40da557e09b5b2cc377d237031bab2becc7cedc07a3"
BINARY_SHA256 = "947a93d2f2f65f3c27bd8bc2a8fc4b6f3b0aac891179ea6a76e60b2dc51d12bb"
BEFORE = (transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT)
FORMS = ("direct", "split")
WIDTHS = (8, 16)
ORDERS = ("linear", "reverse", "alternating", "shuffled")
BANDS = (0, 7, 1, 6, 2, 5, 3, 4)
CHAINS = 1 << 17
ROWS = CHAINS * len(BANDS)
VISITS = 4 * ROWS + 37
FILL = 19 + 4 * (64 * ROWS // 4096) + 5
START = FILL + 7 * ROWS + 8
INSTRUCTIONS = START + 16 * VISITS + 16


@cache
def ring(order):
    """Each start is a position within a band. Keep all seven fixed links."""
    starts = list(range(CHAINS))
    if order == "reverse":
        starts.reverse()
    elif order == "alternating":
        starts[::2] = range(CHAINS // 2)
        starts[1::2] = range(CHAINS - 1, CHAINS // 2 - 1, -1)
    elif order == "shuffled":
        Random(276513).shuffle(starts)
    else:
        require(order == "linear", "unknown row motion")
    sequence = array("I", (b * CHAINS + start for start in starts for b in BANDS))
    links = array("I", [0]) * ROWS
    previous = sequence[-1]
    for row in sequence:
        links[previous] = row
        previous = row
    return sequence, links.tobytes()


def stdin(form, width, order):
    sequence, links = ring(order)
    return pack("<III4084x", FORMS.index(form), width, sequence[0]) + links


@cache
def answer(order):
    # The final link of each pass returns to the first row. Each later
    # pass starts its prefixes with the total of all preceding passes.
    sequence = ring(order)[0]
    rounds, tail = divmod(VISITS, ROWS)
    total = prefixes = distance = lengths = 0
    for i in range(ROWS):
        row = sequence[(i + 1) % ROWS]
        total += row
        prefixes += total
        distance += abs(row - sequence[i])
        lengths += distance
    prior = ROWS * rounds * (rounds - 1) // 2
    prefixes = rounds * prefixes + prior * total
    lengths = rounds * lengths + prior * distance
    total *= rounds
    distance *= rounds
    for i in range(tail):
        total += sequence[i + 1]
        prefixes += total
        distance += abs(sequence[i + 1] - sequence[i])
        lengths += distance
    return pack("<5Q", sequence[tail], total, prefixes, distance, lengths)


@cache
def plan(form):
    """Fill exposes the input pages. Walk rows are hidden until the successor."""
    pages, visits = set(), []
    addresses = 0
    for blocks, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 19 <= pos < FILL - 5:
            require(pos < FILL - 9, "sampled page-touch exit")
        elif FILL <= pos < START - 8:
            row = (pos - FILL) // 7
            require(row < ROWS - 1, "sampled fill exit")
            addresses += 1
            pages.add(row // 1024)
        elif START <= pos < INSTRUCTIONS - 16:
            visit, offset = divmod(pos - START, 16)
            require(visit < VISITS - 1, "sampled walk exit")
            if form == "direct" or offset < 14:
                visits.append(visit)
        else:
            require(pos == 0, "unexpected setup or output sample")
    # Subtract the entry and the first encounter with each conditional.
    return (dict(blocks=blocks, addresses=addresses, regions=len(pages),
                 branch_pairs=blocks - 4 - (form == "split"), changes=0), tuple(visits))


@cache
def _spec(form, width, order):
    """Describe motion between sampled origins of the same signed hop."""
    sequence = ring(order)[0]
    visits = plan(form)[1]
    stride = 4 * width
    pages, previous, direction = set(), {}, {}
    fixed = forward = backward = turns = distant = 0
    for visit in visits:
        i = visit % ROWS
        origin = sequence[i] * stride
        pages.add(origin // 4096)
        if i % len(BANDS) == len(BANDS) - 1:
            continue  # variable link between starts
        fixed += 1
        hop = sequence[i + 1] - sequence[i]
        if hop in previous:
            delta = origin - previous[hop]
            forward += delta > 0
            backward += delta < 0
            distant += abs(delta) >= 1 << 20
            if delta:
                turns += hop in direction and direction[hop] != (delta > 0)
                direction[hop] = delta > 0
        previous[hop] = origin
    return dict(case=f"{form}-{width}-{order}", form=form, width=width, order=order,
                visits=VISITS, instructions=INSTRUCTIONS, band_bytes=stride * CHAINS,
                table_bytes=stride * ROWS, row_samples=len(visits), sampled_row_pages=len(pages),
                fixed_samples=fixed, increasing=forward, decreasing=backward, reversals=turns,
                origin_moves_1mib=distant, input_sha256=benchmark.sha(stdin(form, width, order)),
                expected_sha256=benchmark.sha(answer(order)))


def cases():
    for key in product(FORMS, WIDTHS, ORDERS):
        yield _spec(*key).copy()


def build_binary(work):
    check_source()
    binary = work / "row-motion"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different row motion binary")
    return binary


def build(work):
    binary = build_binary(work)
    return {s["case"]: benchmark.Case(binary, stdin(s["form"], s["width"], s["order"]),
                                      s["expected_sha256"], INSTRUCTIONS) for s in cases()}


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different row motion assembly")


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        target = plan(spec["form"])[0]
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            require(all(work[k] == v for k, v in target.items()) and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "periodic_changes", "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected row motion samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("load_delay_x4", "pressure_x128", "excess_x4"):
                row[arm + "_" + field] = work[field]
        rows[spec["form"], spec["width"], spec["order"]] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(form=f, width=w,
                        reverse_over_linear=ratio((f, w, "reverse"), (f, w, "linear")),
                        alternating_over_linear=ratio((f, w, "alternating"), (f, w, "linear")),
                        shuffled_over_linear=ratio((f, w, "shuffled"), (f, w, "linear")),
                        shuffled_over_alternating=ratio((f, w, "shuffled"), (f, w, "alternating")))
                   for f, w in product(FORMS, WIDTHS)]
    widths = [dict(form=f, order=o, wide_over_narrow=ratio((f, 16, o), (f, 8, o)))
              for f, o in product(FORMS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, widths=widths)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
