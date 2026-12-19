"""Swap narrow and wide direct reads in a scalar update at fixed work.

A forward store feeds the next wide load, including across chunks. A
backward store leaves every future input untouched. The hot traversal
reuses the first narrow chunk but still advances through the wide array.
"""
from functools import cache
from itertools import product
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "read_order.S"
ARCHIVE = model.HERE / "read-order.json.gz"
SOURCE_SHA256 = "860ae5bdff1d612246e5e3958366e82121d11f242cf05b4cce637b3b96b1a8cf"
BINARY_SET = "09e468e96b5eb5f262b2ac531feb7ccec4b2471dcd52c3973f186c255b14a907"
FORMS = {"u8-u32": (1, 4), "u16-u64": (2, 8)}
LAYOUTS = ("fresh", "hot")
PATHS = ("add", "cmov", "independent")
ORDERS = ("narrow", "wide")
CHUNK, CHUNKS = 4096, 1024
VISITS = CHUNK * CHUNKS
SPAN = 2 + 8 * CHUNK + 5
MASK = (1 << 64) - 1


def stdin(layout):
    return pack("<I", int(layout == "fresh"))


def start(form):
    # Eight stores per cache line, four instructions to advance. The
    # allocation includes one guard line on each side of the wide table.
    lines = VISITS * sum(FORMS[form]) // 64 + 2
    return 17 + 12 * lines + 4


def instructions(form):
    return start(form) + CHUNKS * SPAN + 15


@cache
def output(form, layout, path, chunk=CHUNK, chunks=CHUNKS):
    """Sum whole lines for the feedback paths, probe endpoints for independent stores."""
    n, w = FORMS[form]
    total = chunk * chunks
    narrow_lines = chunk * n // 64
    wide_start = total * n // 64 + 1
    first = 1 if n == 1 else 257
    # The wide seed is all ones. The first add carries, so both
    # cmovc and adding one produce the first narrow value. No other
    # feedback add can carry, even with maximal narrow inputs.
    require(chunk % 64 == 0 and total * (1 << (8 * n)) < 1 << (8 * w), "unsupported chunk size")

    def last(line, width):
        word = (0x0101010101010101 + (line << 48)) & MASK
        return word >> (64 - width * 8)

    def line_sum(line):
        top = (257 + line) & 65535
        return 8 * (6 + (top >> 8) + (top & 255) if n == 1 else 3 * 257 + top)

    checksum = 0
    value = -1 if path == "add" else 0
    for i in range(chunks):
        base = i * narrow_lines if layout == "fresh" else 0
        if path == "independent":
            end = wide_start + (i + 1) * chunk * w // 64 - 1
            value = (last(end, w) + last(base + narrow_lines - 1, n) + 1) % (1 << (8 * w))
        else:
            value += sum(map(line_sum, range(base, base + narrow_lines)))
            if path == "add":
                value += chunk
        checksum += value
    return pack("<QQQ", first, value, checksum & MASK)


def cases():
    for i, (form, layout, path) in enumerate(product(FORMS, LAYOUTS, PATHS)):
        n, w = FORMS[form]
        shared = dict(form=form, layout=layout, path=path, visits=VISITS, chunk=CHUNK,
                      narrow_bytes=n * (VISITS if layout == "fresh" else CHUNK), wide_bytes=w * VISITS,
                      displacement=-w if path == "independent" else w, instructions=instructions(form),
                      input_sha256=benchmark.sha(stdin(layout)),
                      expected_sha256=benchmark.sha(output(form, layout, path)))
        for order in ORDERS if i % 2 == 0 else ORDERS[::-1]:
            yield dict(case=f"{form}-{layout}-{path}-{order}", order=order, **shared)


@cache
def samples(form, layout):
    """Replay the two possible first-address traces and the three distinct back edges."""
    n, w = FORMS[form]
    begin = start(form)
    fill, inner, latch = [], [], []
    narrow, wide = set(), set()
    for blocks, target in enumerate(sample_positions(instructions(form)), 1):
        if 17 <= target < begin - 4:
            fill.append(target < begin - 4 - 12)
            continue
        turn, offset = divmod(target - begin, SPAN)
        if not 0 <= turn < CHUNKS:
            require(target == 0, "sampled read-order setup or exit")
        elif offset >= SPAN - 5:
            latch.append(turn + 1 < CHUNKS)
        elif offset >= 2:
            j = (offset - 2) // 8
            i = turn * CHUNK + j
            inner.append(j + 1 < CHUNK)
            narrow.add((i if layout == "fresh" else j) * n // 4096)
            wide.add((64 + i * w) // 4096)
    edges = fill, inner, latch
    # Fill advances a full line, beyond the dense write page tracker.
    # Both reads progress monotonically or stay within two hot pages.
    return (dict(blocks=blocks, addresses=len(inner), branch_pairs=sum(max(0, len(e) - 1) for e in edges),
                 changes=sum(map(transitions, edges))),
            dict(narrow=len(narrow), wide=len(wide)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different read order assembly")


def check_pair(form, narrow_first, wide_first):
    """The two adjacent loads must be the only changed bytes in the whole ELF."""
    small, large = (("0fb6140e", "8b048f") if form == "u8-u32" else ("0fb7144e", "488b04cf"))
    original = bytes.fromhex(small + large)
    require(narrow_first.count(original) == 1 and
            narrow_first.replace(original, bytes.fromhex(large + small)) == wide_first,
            "mismatched read order pair")


def build(work):
    check_source()
    files, hashes = {}, {}
    obj = work / "read-order.o"
    for form, path in product(FORMS, PATHS):
        n, w = FORMS[form]
        pair = []
        for order in ORDERS:
            flags = dict(CHUNK=CHUNK, CHUNKS=CHUNKS, NARROW=n, WIDE=w, INDEPENDENT=int(path == "independent"),
                         SELECT=int(path == "cmov"), WIDE_FIRST=int(order == "wide"))
            name = f"{form}-{path}-{order}"
            target = work / name
            subprocess.run(["gcc", "-c", *(f"-D{k}={v}" for k, v in flags.items()), SOURCE, "-o", obj], check=True)
            subprocess.run(["ld", "-static", "--build-id=none", "-o", target, obj], check=True)
            files[form, path, order] = target
            pair.append(target.read_bytes())
            hashes[name] = benchmark.sha(pair[-1])
        check_pair(form, *pair)
    require(model.fingerprint(hashes) == BINARY_SET, "different read order binaries")
    return {s["case"]: benchmark.Case(files[s["form"], s["path"], s["order"]], stdin(s["layout"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARY_SET,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        form, layout, path, order = (spec[k] for k in ("form", "layout", "path", "order"))
        target, pages = samples(form, layout)
        row = dict(spec, **target, native_ns=native_ns, sampled_pages=pages)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and
                    (arm != "before" or work["regions"] == pages[order]) and
                    not any(work[k] for k in ("serial_pairs", "parallel_pairs", "indirect", "divides",
                                               "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected read order samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("regions", "pressure_x128", "excess_x4", "load_delay_x4"):
                row[arm + "_" + field] = work[field]
        rows[form, layout, path, order] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = []
    for form, layout, path in product(FORMS, LAYOUTS, PATHS):
        pair = ratio((form, layout, path, "narrow"), (form, layout, path, "wide"))
        error = {arm: abs(pair[arm] / pair["native"] - 1) for arm in ("before", "current")}
        spread = {arm: max(v, 1 / v) - 1 for arm, v in pair.items()}
        comparisons.append(dict(form=form, layout=layout, path=path, narrow_over_wide=pair,
                                ratio_error=error, spread=spread))
    summary = {}
    for arm in ("native", "before", "current"):
        spreads = [c["spread"][arm] for c in comparisons]
        summary[arm] = dict(median_spread=median(spreads), worst_spread=max(spreads))
        if arm != "native":
            errors = [c["ratio_error"][arm] for c in comparisons]
            summary[arm].update(median_ratio_error=median(errors), worst_ratio_error=max(errors))
    matched = [dict(form=f, layout=l, order=o,
                    add_over_independent=ratio((f, l, "add", o), (f, l, "independent", o)),
                    cmov_over_independent=ratio((f, l, "cmov", o), (f, l, "independent", o)))
               for f, l, o in product(FORMS, LAYOUTS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, order_summary=summary, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
