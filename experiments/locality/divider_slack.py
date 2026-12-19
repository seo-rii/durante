"""Compare two reset unsigned divisions at increasing levels of independent work."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "divider_slack.S"
ARCHIVE = model.HERE / "divider-slack.json.gz"
SOURCE_SHA256 = "1339d6b107f58b60fc989588fa351e389dcc6cd2264b3788ab01b16b3569a4a9"
BINARY_SET = "d0ff18d9b987cf998b6588911222e9b5be3136c23b13530f55902aaa46db6efe"
WIDTHS = (12, 20, 28, 36, 40, 44, 52, 64)
MODES = ("free", "chain")
TRIPS = 1 << 24
SETUP, STEP, EXIT = 14, 4, 18
DA, QA, RA = 2_013_265_921, 3_000_000_019, 1_431_655_777
DB, QB, RB = 1_000_000_007, 3_900_000_011, 801_234_567
FIRST_A, FIRST_B = QA * DA + RA, QB * DB + RB


def answer(width, trips):
    """The two quotients and two remainders each grow by one per visit."""
    require(width in WIDTHS and 0 < trips <= TRIPS, "invalid divider slack input")
    for divisor, first, remainder in ((DA, FIRST_A, RA), (DB, FIRST_B, RB)):
        require(remainder + trips <= divisor and first + (trips - 1) * (divisor + 1) < 1 << 64,
                "divider progression overflow")
    sums = [trips * seed + trips * (trips - 1) // 2 for seed in (QA, RA, QB, RB)]
    groups = (width - 12) // 4
    return pack("<8Q", *sums, *(trips * groups * value for value in (3, 5, 7, 11)))


def cases():
    for width, mode in product(WIDTHS, MODES):
        # Each visit has a forward jump in the latch and a conditional
        # back edge. One initial jump and one final write check remain.
        yield dict(case=f"{mode}-{width}", mode=mode, width=width, trips=TRIPS, divides=2 * TRIPS,
                   conditional_branches=TRIPS + 1, jumps=TRIPS + 1,
                   instructions=SETUP + TRIPS * (STEP + width) + EXIT,
                   expected_sha256=benchmark.sha(answer(width, TRIPS)))


def source_hash():
    digest = benchmark.sha(SOURCE.read_bytes())
    require(digest == SOURCE_SHA256, "changed divider slack assembly")
    return digest


def build(work):
    source_hash()
    files = {}
    for spec in cases():
        name = spec["case"]
        flags = dict(DA=DA, DB=DB, QA=QA, FIRST_A=FIRST_A, FIRST_B=FIRST_B, TRIPS=TRIPS,
                     INDEX="%rax" if spec["mode"] == "chain" else "%rcx", GROUPS=(spec["width"] - 12) // 4)
        subprocess.run(["gcc", "-c", *(f"-D{k}={v}" for k, v in flags.items()),
                        SOURCE, "-o", "slack.o"], cwd=work, check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", name, "slack.o"], cwd=work, check=True)
        files[name] = benchmark.Case(work / name, b"", spec["expected_sha256"], spec["instructions"])
    digests = {name: benchmark.sha(case.binary.read_bytes()) for name, case in files.items()}
    require(model.fingerprint(digests) == BINARY_SET, "different divider slack binaries")
    return files


def identity():
    return loop_controls.identity(cases(), source_hash(), binaries_sha256=BINARY_SET,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


@cache
def samples(width):
    """The only recurring conditional is the end of the DIV block."""
    end = SETUP + TRIPS * (STEP + width)
    branches = divides = changes = 0
    for blocks, target in enumerate(sample_positions(end + EXIT), 1):
        if SETUP <= target < end:
            visit, offset = divmod(target - SETUP, STEP + width)
            if offset >= STEP:
                changes += int(visit == TRIPS - 1 and branches > 0)
                branches += 1
                # In 1975d67 a non-self branch has no recurrence excess
                # and a sixteen-instruction window for both divisions.
                if offset - STEP < 16:
                    divides += 2
    return dict(blocks=blocks, branch_pairs=max(0, branches - 1), changes=changes, sampled_divides=divides)


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        counts = samples(spec["width"])
        row = dict(spec, **counts, native_ns=native_ns)
        for arm, work in observations.items():
            raw_divides = work["divides"] + work["overlapped_divides"]
            require(raw_divides == counts["sampled_divides"]
                    and all(work[k] == counts[k] for k in ("blocks", "branch_pairs", "changes"))
                    and not any(work[k] for k in ("periodic_changes", "serial_pairs", "parallel_pairs",
                                                  "addresses", "indirect", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected divider slack samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for k in ("pressure_x128", "excess_x4", "overlapped_divides"):
                row[arm + "_" + k] = work[k]
        rows[spec["width"], spec["mode"]] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(width=w, chain_over_free=ratio((w, "chain"), (w, "free")),
                        free_over_short=ratio((w, "free"), (WIDTHS[0], "free")),
                        chain_over_short=ratio((w, "chain"), (WIDTHS[0], "chain"))) for w in WIDTHS]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
