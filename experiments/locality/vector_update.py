"""Cross unrelated reads with the dependency depth and stride of a narrow SIMD update."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require
from locality_client import sample_targets

SOURCE = model.HERE / "vector_update.S"
ARCHIVE = model.HERE / "vector-update.json.gz"
SOURCE_SHA256 = "36a8351502bd38eef460cd50bab5641ad6bd6543f45dd1e437e2688df924f06f"
BINARIES = {
    "depth-1-reads-0": "391a0f36467ccb9d348fbeb98865c01eac4f8190921efc1de471003fdcb3cd53",
    "depth-1-reads-1": "19c2306d5d08a0bbe5aae7337d1def98ce064d6c29005a5cf3f24ab805a41e6d",
    "depth-1-reads-2": "91df6968e6077d61a37e1bbe138783db1d80a4776880da4d059da27ecdf5b6a4",
    "depth-3-reads-0": "838fa86064b02ef3868d60efae648e4ba910ce9c4bad74a0c2a62e1661daf8e6",
    "depth-3-reads-1": "5e69b5b1daa9864077bd7bcd4925571babb22bb039b7768463f4d59095a8dfec",
    "depth-3-reads-2": "4b5e9a14c5c512c4f2dc9ec3b61b920db877cefae61884fd2a393db8b7ae7fe4",
}
WORDS, VISITS = 512, 1 << 25
DELTAS, SIDES = (3, 5, 11), (31, 57)
# Each visit checks the wrapped byte index then executes one MOVD update.
# A scalar sum uses a register or a separate hot word in either case.
START, INDEX, UPDATE = 20, 4, 12
END = START + VISITS * (INDEX + UPDATE)
INSTRUCTIONS = END + 11


@cache
def fixture(step):
    """Check every destination and both independent sums, for either dependency order."""
    require(step in (0, 4) and VISITS % WORDS == 0, "invalid vector update stride")
    seeds = [13 * i + 17 for i in range(WORDS)]
    head = pack(f"<{WORDS}I", *seeds) + pack("<6I", 0, 0, step, *DELTAS)
    raw = head.ljust(4 * WORDS + 64, b"\0") + pack("<I60xI", *SIDES)
    visits = [VISITS // WORDS] * WORDS if step else [VISITS] + [0] * (WORDS - 1)
    result = [v + n * sum(DELTAS) for v, n in zip(seeds, visits, strict=True)]
    return raw, pack(f"<{WORDS + 2}I", *result, *(VISITS * v for v in SIDES))


def cases():
    for depth, reads, step in product((1, 3), range(3), (0, 4)):
        binary = f"depth-{depth}-reads-{reads}"
        raw, result = fixture(step)
        yield dict(case=f"{binary}-step-{step}", binary=binary, depth=depth, extra_reads=reads,
                   step_bytes=step, visits=VISITS, instructions=INSTRUCTIONS,
                   input_sha256=benchmark.sha(raw), expected_sha256=benchmark.sha(result))


def update_geometry(*, start, index, update, visits, instructions, offset, group=None):
    """Replay two-block loops. Offset maps the zero-based visit to a byte address."""
    end = start + visits * (index + update)
    targets = iter(sample_targets(instructions))
    require(next(targets, None) == (0, 0), "missing vector entry")
    # The initial sample covers the same five-instruction read block.
    # Both loop PCs are conditional. Each loses its first branch pair.
    blocks = 1
    # All arrays are page aligned and fit within the region table.
    pages = set()
    previous = previous_group = None
    addresses = close = same = same_group = 0
    near = stationary = paired = changing = 0
    recent = set()
    streak = still = 0
    moved = False
    # A prefix containing at most two distinct addresses, including
    # secondary probes. An address outside this set restarts the span.
    span = 0
    last = 0
    for target, phase in targets:
        blocks += 1
        require(start <= target < end, "unexpected vector setup or exit sample")
        visit, pos = divmod(target - start, index + update)
        if pos < index:
            continue
        require(visit + 1 < visits, "sampled final vector update")
        address = offset(visit)
        addresses += 1
        pages.add(address // 4096)
        nearby = previous is not None and abs(previous - address) <= 64
        close += nearby
        same += previous == address
        if group is not None:
            run = group(visit)
            same_group += previous_group == run
            previous_group = run

        # Classify this regular sample using only earlier probes. The
        # index check can occupy intervening samples. A gap greater than
        # eight samples expires the probe history, even for a fixed PC.
        if previous != address or blocks - last > 8:
            still = 0
        else:
            still += 1
        if previous is None or blocks - last > 8:
            recent = {address}
            streak = span = 0
            moved = nearby = False
        else:
            if address not in recent:
                recent = {previous, address}
                span = 0
            span += 1
        if streak >= 20 or still >= 20:
            stationary += 1
        elif moved:
            if span >= 20:
                paired += 1
            else:
                changing += 1
        elif nearby:
            if previous == address:
                stationary += 1
            else:
                near += 1
        # Probe a potential return to a stationary address. Three
        # regular visits to the same word can happen by chance in
        # a short ring. Keep the long window for a known pair.
        confirm = moved and still == 2 and span < 20 and streak < 20
        if not (phase & 15) or confirm:
            # One index block and the next update fit before the next
            # target. The probe tests the immediately following visit.
            following = offset(visit + 1)
            if following == address:
                streak += 1
                if confirm:
                    still = 20
            else:
                moved = True
                streak = still = 0
                if following not in recent:
                    recent = {address, following}
                    span = 0
        last, previous = blocks, address
    counts = dict(blocks=blocks, branch_pairs=blocks - 3, addresses=addresses, regions=len(pages),
                  close_updates=close, same_updates=same, warmup_near=near,
                  stationary_updates=stationary, paired_updates=paired, changing_updates=changing)
    if group is not None:
        counts["same_run_updates"] = same_group
    return counts


def pressure(counts, *, loads, arm, depth, index, update):
    """Replay separately rounded entry, load and recurrence charges in 1/128 units."""
    def charge(units, length):
        return (128 * units + length // 2) // length

    updates = counts["addresses"]
    checks = counts["blocks"] - 1 - updates
    base = charge(1, 5) + checks * charge(1, index) + updates * charge(1 + 2 * loads, update)
    if arm == "before":
        return base + counts["close_updates"] * charge(40 - update, update)
    # Each dependent combine after the first adds one cycle to a forwarded
    # value. With two interleaved destinations half the critical path
    # can overlap. A sweep pays only the ordinary issue and read costs.
    extra = 4 * (depth - 1)
    near = charge(40 + extra - update, update)
    same = charge(56 + extra - 2 * loads - update, update)
    pair = charge(max(0, 28 + extra // 2 - 2 * loads - update), update)
    return (base + counts["warmup_near"] * near + counts["stationary_updates"] * same
            + counts["paired_updates"] * pair)


def check_observations(row, observations, prices, *, loads, depth, index, update):
    for arm, work in observations.items():
        expected = pressure(row, loads=loads, arm=arm, depth=depth, index=index, update=update)
        require(all(work[k] == row[k] for k in ("blocks", "branch_pairs", "addresses", "regions"))
                and work["pressure_x128"] == expected
                and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                              "changes", "periodic_changes", "excess_x4", "write_evictions",
                                              "load_delay_x4", "overlapped_divides", "bounded_hops",
                                              *model.native.REP_LOCALITY)),
                f"{row['case']}: unexpected {arm} vector update samples")
        row[arm + "_ns"] = model.estimate_ns(work, prices)
        row[arm + "_pressure_x128"] = work["pressure_x128"]


@cache
def sample_plan(step):
    return update_geometry(start=START, index=INDEX, update=UPDATE, visits=VISITS, instructions=INSTRUCTIONS,
                           offset=lambda visit: (visit + 1) * step % (4 * WORDS))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different vector update assembly")


def build(work):
    check_source()
    files, binaries = {}, {}
    for spec in cases():
        name = spec["binary"]
        if name not in binaries:
            binary = work / name
            obj = binary.with_suffix(".o")
            subprocess.run(["gcc", "-c", f"-DREADS={spec['extra_reads']}", f"-DDEPTH={spec['depth']}",
                            f"-DWORDS={WORDS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
            subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
            require(benchmark.sha(binary.read_bytes()) == BINARIES[name], f"different {name} binary")
            binaries[name] = binary
        raw, _ = fixture(spec["step_bytes"])
        files[spec["case"]] = benchmark.Case(binaries[name], raw, spec["expected_sha256"], INSTRUCTIONS)
    return files


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARIES.copy(),
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        depth, reads, step = spec["depth"], spec["extra_reads"], spec["step_bytes"]
        row = dict(spec, **sample_plan(step), native_ns=native_ns)
        check_observations(row, observations, prices, loads=1 + reads, depth=depth, index=INDEX, update=UPDATE)
        rows[depth, reads, step] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = []
    for key, row in rows.items():
        depth, reads, step = key
        comparisons.append(dict(case=row["case"], over_zero_reads=ratio(key, (depth, 0, step)),
                                over_one_add=ratio(key, (1, reads, step)),
                                over_sweep=ratio(key, (depth, reads, 4))))
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
