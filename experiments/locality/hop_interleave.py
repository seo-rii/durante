"""Exercise interleaved serial chains with either shared or separate PC history."""
from collections import deque
from functools import cache
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "hop_interleave.S"
ARCHIVE = model.HERE / "hop-interleave.json.gz"
BEFORE = "1084552646f876d90df7be2a2c878bcbaacb7fbe"
BEFORE_CLIENT = "506a654c1d0a7fdc9db1e0c4bcce637ea694bd256b23faa357d10980f12e30d4"
SOURCE_SHA256 = "c725dcd947a3fd59f93e566b6b488c24c1c56439e7a476d4bff9123dddcb2057"
BINARIES = {
    "apart": "cb21e2c0382bf01f237204a1a063b5ae3afcfa34761a4ff5bb92f2e4f75d4dee",
    "clash": "0aa44398a512152ce23a9b2531f33c88027a19129504ca019269a8abed8bb394",
}
# Low twelve PC bits. Both second loads and their branches fit inside
# the same 16-byte fetch group. The first load is at 208 in both guests.
SECOND_PC = {"apart": 500, "clash": 496}
VISITS = (1 << 22) - 1
CHUNKS = (69, 15709, 1398101)  # about 0.07, 15 and 1365 regular samples per turn
OFFSET = 1 << 24
# Each tuple is (mask, multiplier, increment). The two rotation cases
# use identical indices and initializations, changing only the read base.
COMPACT = (2047, 1, 33)
ROTATION = (524287, 1, 65536)
PROFILES = {
    "near": ((2047, 1, 1), COMPACT, OFFSET),
    "rotate": (ROTATION, ROTATION, OFFSET),
    "shared": (ROTATION, ROTATION, 0),
    "middle": ((65535, 0x9e3779c1, 0x6a09e621), (32767, 1, 4097), OFFSET),
    "mixed": ((4194303, 0x9e3779c1, 0x6a09e621), COMPACT, OFFSET),
}


def stdin(profile, chunk):
    a, b, offset = PROFILES[profile]
    return pack("<9I", *a, *b, offset, chunk, VISITS // chunk)


def settings():
    for profile in PROFILES:
        for chunk in CHUNKS:
            yield profile, chunk
    # This cadence aligns the sampled origin of both sites for a direct
    # check of PC-qualified line reuse, independently of their span slots.
    yield "shared", 23


def cases():
    for i, (profile, chunk) in enumerate(settings()):
        a, b, _ = PROFILES[profile]
        # Each cycle divides 2**22. The last index precedes zero.
        ends = [-step * pow(factor, -1, mask + 1) & mask for mask, factor, step in (a, b)]
        digest = benchmark.sha(pack("<4I", *ends, 3 * VISITS, 5 * VISITS))
        rounds, remainder = divmod(VISITS, chunk)
        require(not remainder, "incomplete interleaved round")
        work = 40 + 8 * (a[0] + b[0] + 2) + 8 * VISITS + 6 * rounds
        for layout in (BINARIES if i % 2 == 0 else reversed(BINARIES)):
            yield dict(case=f"hop-{profile}-{chunk}-{layout}", profile=profile, layout=layout, chunk=chunk,
                       visits_per_site=VISITS, instructions=work, input_sha256=benchmark.sha(stdin(profile, chunk)),
                       expected_sha256=digest)


def index_at(chain, visit):
    """Sum the geometric series modulo the table length before masking."""
    mask, factor, step = chain
    amount = visit
    if factor != 1:
        divisor = factor - 1
        amount = (pow(factor, visit, (mask + 1) * divisor) - 1) // divisor
    return (step * amount) & mask


def bounded(hops, *, separate, gap):
    """Count distant hops after warmup with no 8 MiB jump in the last eight."""
    last, histories = {}, [deque(maxlen=8), deque(maxlen=8)]
    total = 0
    for tick, site, distance in hops:
        slot = site if separate else 0
        recent = histories[slot]
        if slot not in last or last[slot][0] != site or tick - last[slot][1] > gap:
            recent.clear()
        last[slot] = site, tick
        recent.append(distance)
        total += distance > 64 and len(recent) >= 4 and max(recent) < 1 << 23
    return total


def line_probe(events):
    """Compare PC-tagged and address-only reuse for the shared eight-node ring.

    Both sites first sample node four. Their eight relative lines map to
    distinct sets. Two entries per set retain the last visit from each site.
    A wrap spans 1.75 MiB, every other move spans 256 KiB.
    """
    recent = [deque(maxlen=8), deque(maxlen=8)]
    last, first, lines = {}, {}, {}
    by_site = {}
    cross = tagged = untagged = separate = 0
    for tick, site, node in events:
        prev, prior_node = last.get(site, (tick, None))
        require(tick - prev <= 256 and (site in first or node == 4), "different shared ring sampling")
        first.setdefault(site, tick)
        recent[site].append(node)
        seen, reader = lines.get(node, (0, None))
        reusable = seen >= first[site] and tick - seen <= 256
        cross += reusable and reader != site
        if len(recent[site]) >= 4 and not (prior_node == node and tick - prev <= 8):
            # Four instructions per visit. A long reuse retains eight cycles.
            cold = 4 * (64 if 7 in recent[site] else 32)
            cost = (0 if tick - seen <= 8 else 4 * 8) if reusable else cold
            tagged += cost if reader == site else cold
            untagged += cost
            gap = tick - by_site.get((site, node), -256)
            separate += 0 if gap <= 8 else 4 * 8 if gap <= 256 else cold
        by_site[site, node] = tick
        lines[node] = tick, site
        last[site] = tick, node
    return dict(cross_site_matches=cross, tagged_x4=tagged, untagged_x4=untagged, two_way_x4=separate)


@cache
def samples(profile, chunk):
    """Map exact instruction positions to table writes, reads and completed hops."""
    a, b, offset = PROFILES[profile]
    start_b = 13 + 8 * (a[0] + 1) + 6
    start = start_b + 8 * (b[0] + 1) + 9
    rounds = VISITS // chunk
    end = start + rounds * (8 * chunk + 6)
    writes, reads, hops, nodes = [], [], [], []
    # Two initialization branches, two inner back edges and the outer latch.
    edges = [[], [], [], [], []]
    for tick, target in enumerate(sample_positions(end + 12), 1):
        if target < start:
            site = int(target >= start_b)
            index = (target - (13, start_b)[site]) // 8
            mask = (a, b)[site][0]
            if 0 <= index <= mask:
                writes.append(site * (OFFSET >> 12) + index // 1024)
                edges[site].append(index != mask)
            continue
        turn, phase = divmod(target - start, 8 * chunk + 6)
        if target >= end:
            continue
        site, within = divmod(phase, 4 * chunk + 2)
        if site == 2:
            edges[4].append(turn + 1 < rounds)
        elif within >= 2:
            # Ignore the mov/jmp entering each loop. Its last read
            # samples a page but the exit cannot complete a hop.
            visit = (within - 2) // 4
            chain = (a, b)[site]
            index = index_at(chain, turn * chunk + visit)
            reads.append(site * (offset >> 12) + index // 1024)
            taken = visit + 1 < chunk
            edges[2 + site].append(taken)
            if taken:
                mask, factor, step = chain
                successor = (factor * index + step) & mask
                hops.append((tick, site, 4 * abs(successor - index)))
                if profile == "shared" and chunk == 23:
                    nodes.append((tick, site, index >> 16))
    raw = dict(blocks=tick, branch_pairs=sum(max(0, len(e) - 1) for e in edges),
               changes=sum(map(transitions, edges)), serial_pairs=len(hops),
               serial_far=sum(d > 64 for _, _, d in hops), **stream.region_counts(writes, reads))
    # Also replay separate PCs with the shorter gap, so a gain from
    # retaining a site can be distinguished from a longer lifetime.
    bounds = dict(before=bounded(hops, separate=False, gap=8),
                  apart_gap8=bounded(hops, separate=True, gap=8),
                  clash=bounded(hops, separate=False, gap=256),
                  apart=bounded(hops, separate=True, gap=256))
    if nodes:
        bounds["line_probe"] = line_probe(nodes)
    return raw, bounds


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different interleaved assembly")


def build(work):
    check_source()
    files = {}
    obj = work / "hop.o"
    for layout, pc in SECOND_PC.items():
        binary = work / f"hop-{layout}"
        subprocess.run(["gcc", "-c", f"-DSECOND_PC={pc}", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARIES[layout], f"different {layout} interleaved chain")
        files[layout] = binary
    return {s["case"]: benchmark.Case(files[s["layout"]], stdin(s["profile"], s["chunk"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARIES.copy(),
                                  prior=(BEFORE, BEFORE_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    """Verify both executables against the same two-way history model."""
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        profile, chunk, layout = spec["profile"], spec["chunk"], spec["layout"]
        target, bounds = samples(profile, chunk)
        # A second way suffices for either layout, since there are exactly two sites.
        predictions = dict(direct=bounds[layout], two_way=bounds["apart"])
        row = dict(spec, **target, native_ns=native_ns, expected_bounded_hops=predictions,
                   separate_gap8_bounded_hops=bounds["apart_gap8"])
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and not any(work[k] for k in
                    ("parallel_pairs", "indirect", "divides", "overlapped_divides", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected interleaved samples")
            expected = bounds["before"] if arm == "before" else predictions["two_way"]
            require(work["bounded_hops"] == expected, f"{spec['case']}: wrong {arm} bounded hops")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("bounded_hops", "load_delay_x4"):
                row[arm + "_" + field] = work[field]
        # The line probe assumes the two span histories survive independently.
        if "line_probe" in bounds:
            row["line_probe"] = bounds["line_probe"]
            require(row["current_load_delay_x4"] == row["line_probe"]["two_way_x4"],
                    f"{spec['case']}: wrong shared line delay")
        for field in ("periodic_changes", "excess_x4", "pressure_x128"):
            require(observations["before"][field] == observations["current"][field],
                    f"{spec['case']}: different {field}")
            row[field] = observations["before"][field]
        rows[profile, chunk, layout] = row

    def ratio(a, b):
        values = {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}
        errors = {arm: abs(values[arm] / values["native"] - 1) for arm in ("before", "current")}
        return dict(values, absolute_ratio_error=errors)

    comparisons = [dict(profile=p, chunk=c, clash_over_apart=ratio((p, c, "clash"), (p, c, "apart")))
                   for p, c in settings()]
    matched = [dict(profile=p, layout=l, short_over_long=ratio((p, CHUNKS[0], l), (p, CHUNKS[-1], l)))
               for p in PROFILES for l in BINARIES]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
