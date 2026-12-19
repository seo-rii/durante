"""Vary the length and address dependency of an equal-work memory comparison."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, branch_paths, default_model as model, loop_controls, stream, transfer
from .branch_paths import ROWS, ROUNDS, VISITS
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "compare_window.S"
ARCHIVE = model.HERE / "compare-window.json.gz"
SOURCE_SHA256 = "423dcfdec1015847efa894135588ab245f7245d754f573b404282d550fa4a10f"
BINARY_SHA256 = {
    "direct": "0598883b3830becb4e76775345dca3c7804b2e3cb104b249f357313837437181",
    "calculated": "04fba3d2155ada5ab4c5f5c10b54f6c7a6f76e1604c8ecebd910c1569bd37804",
}
HEADS = (3, 7, 11, 12, 16, 24)
ORDERS = ("random", "bursts", "sorted")
FORMS = tuple(BINARY_SHA256)
# Dispatch also clears the four independent padding registers. Each
# visit ends with a two-instruction arm and a four-instruction latch.
SETUP, FINISH = 19, 13


def stdin(head, order):
    return pack("<I4092x", HEADS.index(head)) + branch_paths.fixture(order)[0]


def span(head):
    return 3 + ROWS * (head + 2 + 4) + 2


def cases():
    for i, (head, order) in enumerate(product(HEADS, ORDERS)):
        _, answer, flips = branch_paths.fixture(order)
        shared = dict(head=head, order=order, visits=VISITS, transitions=flips,
                      instructions=SETUP + ROUNDS * span(head) + FINISH,
                      input_sha256=benchmark.sha(stdin(head, order)), expected_sha256=answer)
        for form in (FORMS if i % 2 == 0 else FORMS[::-1]):
            yield dict(case=f"{form}-{head}-{order}", form=form, **shared)


@cache
def samples(head, order):
    """Recover the three sampled branch sequences in the original client."""
    flags = branch_paths.fixture(order)[0]
    length = span(head)
    decisions, latch, passes = [], [], []
    pages = set()
    for blocks, target in enumerate(sample_positions(SETUP + ROUNDS * length + FINISH), 1):
        turn, pos = divmod(target - SETUP, length)
        if not 0 <= turn < ROUNDS or pos < 3:
            continue
        if pos >= length - 2:
            passes.append(turn != ROUNDS - 1)
            continue
        visit, item = divmod(pos - 3, head + 6)
        if item < head:
            decisions.append(flags[visit])
            pages.add(visit // 4096)
        elif item >= head + 2:
            latch.append(visit != ROWS - 1)
    edges = (decisions, latch, passes)
    return dict(blocks=blocks, sampled_heads=len(decisions), sampled_pages=len(pages),
                branch_pairs=sum(max(0, len(e) - 1) for e in edges), changes=sum(map(transitions, edges)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different compare window assembly")


def check_layout(direct, calculated):
    # LEA -1(%rsi),%rax, followed by CMPB $0,disp8(base) and JNE.
    # Preserve the entire ELF, including all branch addresses and targets.
    a = bytes.fromhex("48 8d 46 ff 80 7e 00 00 75")
    b = bytes.fromhex("48 8d 46 ff 80 78 01 00 75")
    require(direct.count(a) == len(HEADS) and direct.replace(a, b) == calculated,
            "different comparison layout")


def build(work):
    check_source()
    obj = work / "compare-window.o"
    files = {}
    for i, form in enumerate(FORMS):
        binary = work / f"compare-window{i}"
        subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DCALCULATED={i}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256[form], f"different {form} comparison binary")
        files[form] = binary
    check_layout(*(files[f].read_bytes() for f in FORMS))
    return {s["case"]: benchmark.Case(files[s["form"]], stdin(s["head"], s["order"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256.copy(),
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        form, head, order = spec["form"], spec["head"], spec["order"]
        counts = samples(head, order)
        row = dict(spec, **counts, native_ns=native_ns)
        # Only the direct form has a ready address at block entry. The
        # calculated form uses a separate comparison history at the exit.
        address = (counts["sampled_heads"], counts["sampled_pages"]) if form == "direct" else (0, 0)
        for arm, work in observations.items():
            changes = work["changes"] + work["periodic_changes"]
            require(work["blocks"] == counts["blocks"] and (work["addresses"], work["regions"]) == address
                    and not any(work[k] for k in ("divides", "serial_pairs", "parallel_pairs", "indirect",
                                                 "excess_x4", "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected compare window samples")
            if arm == "before":
                require(work["branch_pairs"] == counts["branch_pairs"] and changes == counts["changes"],
                        f"{spec['case']}: different original branch history")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_changes"] = changes
            for key in ("branch_pairs", "periodic_changes", "pressure_x128", "load_delay_x4", "addresses", "regions"):
                row[arm + "_" + key] = work[key]
        rows[form, head, order] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(form=f, head=h, random_over_sorted=ratio((f, h, "random"), (f, h, "sorted")),
                        bursts_over_sorted=ratio((f, h, "bursts"), (f, h, "sorted")))
                   for f, h in product(FORMS, HEADS)]
    matched = [dict(head=h, order=o, calculated_over_direct=ratio(("calculated", h, o), ("direct", h, o)))
               for h, o in product(HEADS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
