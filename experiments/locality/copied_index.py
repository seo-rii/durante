"""Compare direct and copied indices on exactly the same moving pages.

Each visit includes an independent direct read in a second block. It
anchors the page history so that a missing sign extension can change the
region count even when all indices from the end of the table are negative.
"""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "copied_index.S"
ARCHIVE = model.HERE / "copied-index.json.gz"
SOURCE_SHA256 = "26d0464e2656963c1b68567b90f8bc36ffde66c3c8eacb4038a55ce031d88202"
BINARY_SET = "7d465fc7a528fa0c26fa5adb00f47920324fd4d6ae2ef52ae486ae1f55e0ba96"
BEFORE = (transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT)
PAGES = 8192
LAYOUTS = {"hot": 16, "spread": PAGES}
EXTRAS = ("single", "stack", "anchor")
FORMS = ("direct", "zero", "sign", "override")
STEP = 4051
VISITS = 1 << 21
START = 18 + 5 * PAGES + 5
INSTRUCTIONS = START + 25 * VISITS + 13


def stdin(layout):
    return pack("<I", LAYOUTS[layout] - 1)


@cache
def output(layout):
    # The page is periodic and contains its ordinal plus one. Sum the
    # remaining loop counts at all recurrences of each position.
    pages = LAYOUTS[layout]
    copies, tail = divmod(VISITS, pages)
    require(not tail and not pages & (pages - 1), "invalid page cycle")
    base = pages * copies * (copies - 1) // 2
    total = sum((base + i * copies) * (1 + i * STEP % pages) for i in range(1, pages + 1))
    return pack("<3Q", total, total, 19 * VISITS)


def cases():
    for layout, extra, form in product(LAYOUTS, EXTRAS, FORMS):
        yield dict(case=f"{layout}-{extra}-{form}", layout=layout, extra=extra, form=form,
                   pages=LAYOUTS[layout], visits=VISITS, instructions=INSTRUCTIONS,
                   input_sha256=benchmark.sha(stdin(layout)), expected_sha256=benchmark.sha(output(layout)))


@cache
def samples(layout):
    """Replay the primary read, no first address, or the later fixed address."""
    sets = {name: [{} for _ in range(1024)] for name in ("primary", "omitted", "anchor")}
    traces = {name: dict(addresses=0, regions=0) for name in sets}
    # Four distinct conditional sites including the page fill. All
    # sampled exits remain taken. The 4 KiB fill stride is not dense.
    sites = set()
    for blocks, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 18 <= pos < START - 5:
            require(pos < START - 10, "sampled page fill exit")
            sites.add("fill")
            continue
        visit, offset = divmod(pos - START, 25)
        if not 0 <= visit < VISITS:
            require(pos == 0, "sampled copied index setup or output")
            continue
        if offset < 11:
            sites.add("prepare")
            continue
        first = offset < 20
        require(first or visit != VISITS - 1, "sampled reference exit")
        sites.add("first" if first else "reference")
        page = (VISITS - visit) * STEP % LAYOUTS[layout]
        for name, counters in traces.items():
            if first and name == "omitted":
                continue
            selected = PAGES if first and name == "anchor" else page
            counters["addresses"] += 1
            counters["regions"] += loop_controls.new_page(sets[name], selected)
    fixed = dict(blocks=blocks, branch_pairs=blocks - 1 - len(sites), changes=0,
                 divides=0, indirect=0, write_evictions=0)
    return fixed, traces


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different copied index assembly")


def check_variants(direct, zero, sign):
    """Only the copies and first addressing mode may differ across the three ELFs."""
    original = bytes.fromhex("4489c24889d6438b0496")
    require(direct.count(original) == 1 and
            direct.replace(original, bytes.fromhex("4489c24889d6418b04b6")) == zero and
            direct.replace(original, bytes.fromhex("4963d14889d6418b04b7")) == sign,
            "mismatched copied index variants")


def build(work):
    check_source()
    binaries, hashes = {}, {}
    obj = work / "copied-index.o"
    for extra, form in product(EXTRAS, FORMS):
        flags = dict(PAGES=PAGES, VISITS=VISITS, STEP=STEP, DIRECT=int(form == "direct"),
                     SIGNED=int(form == "sign"), OVERRIDE=int(form == "override"),
                     STACK=int(extra == "stack"), EXTRA=int(extra == "anchor"))
        name = f"{extra}-{form}"
        binary = work / name
        subprocess.run(["gcc", "-c", *(f"-D{k}={v}" for k, v in flags.items()), SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        binaries[extra, form] = binary
        hashes[name] = benchmark.sha(binary.read_bytes())
    for extra in EXTRAS:
        check_variants(*(binaries[extra, f].read_bytes() for f in ("direct", "zero", "sign")))
    require(model.fingerprint(hashes) == BINARY_SET, "different copied index binaries")
    return {s["case"]: benchmark.Case(binaries[s["extra"], s["form"]], stdin(s["layout"]),
                                      s["expected_sha256"], INSTRUCTIONS) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARY_SET, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        layout, extra, form = spec["layout"], spec["extra"], spec["form"]
        fixed, traces = samples(layout)
        old = "primary" if form == "direct" else "anchor" if extra == "anchor" else "omitted"
        row = dict(spec, **fixed, native_ns=native_ns, primary=traces["primary"].copy())
        for arm, work in observations.items():
            # A later direct read takes priority. The extra stack
            # read leaves the first observation available for either copy.
            recover = arm == "current" and form in ("zero", "sign") and extra != "anchor"
            trace = "primary" if recover else old
            require(all(work[k] == v for k, v in {**fixed, **traces[trace]}.items())
                    and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "periodic_changes",
                                                 *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected copied index samples")
            row[arm + "_trace"] = trace
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("addresses", "regions", "pressure_x128", "excess_x4", "load_delay_x4"):
                row[arm + "_" + field] = work[field]
        rows[layout, extra, form] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(layout=l, extra=e, form=f, over_direct=ratio((l, e, f), (l, e, "direct")))
                   for l, e, f in product(LAYOUTS, EXTRAS, FORMS[1:])]
    layouts = [dict(extra=e, form=f, spread_over_hot=ratio(("spread", e, f), ("hot", e, f)))
               for e, f in product(EXTRAS, FORMS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, layouts=layouts)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
