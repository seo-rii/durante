"""Repeat one computed memory comparison at different page spacings.

A single executable visits the same number of keys and always falls
through. Steps of 64 pages put every key in one four-way history set.
Changing the step to 65 separates those pages without changing the work.
"""
from functools import cache
from struct import pack, unpack_from
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "comparison_reuse.S"
ARCHIVE = model.HERE / "comparison-reuse.json.gz"
SOURCE_SHA256 = "eacc5c9ac9735d81f8f4ae8a2391564ed76ad850d9737dd1fcb20460d034aa1a"
BINARY_SHA256 = "a8528c32ecc6d903cad0a43c54664d563f447224effcdd2a12855dafbcbdbf27"
BEFORE = (transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT)
ROWS, ROUNDS, PAGES = 1 << 16, 64, 512
# Each pass has two setup instructions and two at the end. Each
# visit consists of a key (5), comparison (3) and loop latch (4).
START, SPAN = 12 + 5 * PAGES, 4 + 12 * ROWS
INSTRUCTIONS = START + ROUNDS * SPAN + 11
PROFILES = {
    "same": (1, 1), "near": (2, 7), "boundary": (2, 8), "distant": (2, 64),
    "four": (4, 64), "five": (5, 64), "five-split": (5, 65),
    "eight": (8, 64), "eight-split": (8, 65), "full": (PAGES, 1),
}


@cache
def stdin(profile):
    pages, step = PROFILES[profile]
    return pack(f"<{ROWS}I", *(4096 * step * (i % pages) for i in range(ROWS)))


def cases():
    answer = benchmark.sha(pack("<Q", ROWS * ROUNDS))
    for name, (pages, step) in PROFILES.items():
        yield dict(case=name, pages=pages, step_pages=step, visits=ROWS * ROUNDS,
                   instructions=INSTRUCTIONS, input_sha256=benchmark.sha(stdin(name)), expected_sha256=answer)


def waits(pages, *, previous=False):
    """Replay only the sampled comparison addresses, in observation order."""
    history = loop_controls.ComparisonPages(previous=previous)
    prior = None
    prior_far = False
    pairs = misses = delay = 0
    for page in pages:
        cold = history.insert(page)
        distance = 0 if prior is None else abs(page - prior)
        far = distance >= 8
        if prior_far and far:
            pairs += 1
            if cold:
                misses += 1
                # The 512-page arena cannot reach the 4 MiB tier. Both
                # clients add the excess above the first sixteen cycles.
                if distance >= 128:
                    cycles = 64 if distance >= 256 else 32
                    delay += (16 * (cycles - 16) + 1) // 3
        prior, prior_far = page, far
    return pairs, misses, delay


@cache
def samples():
    """Split the fixed instruction schedule into key, comparison and latch samples."""
    keys = latches = 0
    probes = []
    regions = set()
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        if target == 0:
            continue
        turn, phase = divmod(target - START, SPAN)
        index, step = divmod(phase - 2, 12)
        # No pass boundaries, final latch exits or arena initialization
        # occur at these sample positions. Both branch sites are stable.
        require(0 <= turn < ROUNDS and 0 <= index < ROWS and (step < 8 or index + 1 < ROWS),
                "unexpected setup or exit sample")
        if step < 5:
            keys += 1
            regions.add(index // 1024)
        elif step < 8:
            probes.append(index)
        else:
            latches += 1
    counts = dict(blocks=blocks, addresses=keys, regions=len(regions),
                  branch_pairs=max(0, len(probes) - 1) + max(0, latches - 1))
    # Round 128 * (one entry + twice the read count) / block length.
    base = 26 + 77 * keys + 128 * len(probes) + 32 * latches
    return counts, base, tuple(probes)


def source_hash():
    digest = benchmark.sha(SOURCE.read_bytes())
    require(digest == SOURCE_SHA256, "different comparison reuse assembly")
    return digest


def build(work):
    source_hash()
    binary, obj = work / "comparison", work / "comparison.o"
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DPAGES={PAGES}",
                    SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different comparison reuse binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["case"]), s["expected_sha256"], s["instructions"])
            for s in cases()}


def identity():
    return loop_controls.identity(cases(), source_hash(), binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    counts, base, probes = samples()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        name = spec["case"]
        contents = stdin(name)
        pages = [unpack_from("<I", contents, 4 * i)[0] // 4096 for i in probes]
        pairs, misses, delay = waits(pages)
        _, _, prior_delay = waits(pages, previous=True)
        # The first observation establishes the successor. The next
        # sixteen matching observations build the streak. A page hit
        # can hide the wait only on the following comparison.
        early_pairs, early_misses, _ = waits(pages[:17])
        early_hits = early_pairs - early_misses
        row = dict(spec, **counts, native_ns=native_ns, probe_samples=len(probes),
                   far_pairs=pairs, cold_pairs=misses, early_hits=early_hits,
                   base_pressure_x128=base, before_load_delay_x4=prior_delay, load_delay_x4=delay)
        for arm, work in observations.items():
            # Sixteen cycles exceed the remaining budget for a three-instruction block.
            pressure = base + (2048 - 128) * (pairs if arm == "before" else misses + early_hits)
            require(all(work[k] == v for k, v in counts.items()) and
                    work["pressure_x128"] == pressure and
                    work["load_delay_x4"] == (prior_delay if arm == "before" else delay) and
                    not any(work[k] for k in ("changes", "periodic_changes", "indirect", "divides", "excess_x4",
                                              "serial_pairs", "parallel_pairs", "write_evictions",
                                              *model.native.REP_LOCALITY)), f"{name}: unexpected comparison work")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_pressure_x128"] = pressure
        rows[name] = row
    comparisons = []
    for name, row in rows.items():
        if name != "same":
            ratios = {arm: row[arm + "_ns"] / rows["same"][arm + "_ns"] for arm in ("native", "before", "current")}
            comparisons.append(dict(case=name, over_same=ratios))
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
