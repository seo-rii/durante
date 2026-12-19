"""Vary consecutive updates to each word at equal work and equal final output."""
from collections import defaultdict
from functools import cache
from itertools import product
from struct import pack, unpack_from
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer, vector_update
from .vector_update import INDEX, START, UPDATE, WORDS
from collect import require

SOURCE = model.HERE / "vector_reuse.S"
ARCHIVE = model.HERE / "vector-reuse.json.gz"
SOURCE_SHA256 = "ca67644dc96b4e9fe755a82ba46b5e6cb372a63ee33c456fe4003971c7bad080"
BINARY_SET = "cd642146d25cf19a3cdba254e71275c2d44f518cdf6524b6d79ccd96bc8df645"
SHIFTS = range(11)
VISITS = 1 << 24
END = START + VISITS * (INDEX + UPDATE)
INSTRUCTIONS = END + 11


def fixture():
    """Every complete pass updates all 512 destinations equally, even across wrap."""
    raw, _ = vector_update.fixture(0)  # The shift replaces the stride. Its setup load remains.
    seeds = unpack_from(f"<{WORDS}I", raw)
    gain = VISITS // WORDS * sum(vector_update.DELTAS)
    return raw, pack(f"<{WORDS + 2}I", *(x + gain for x in seeds), *(VISITS * x for x in vector_update.SIDES))


def cases():
    raw, result = fixture()
    for depth, reads, shift in product((1, 3), (0, 2), SHIFTS):
        repeats = 1 << shift
        passes, tail = divmod(VISITS, WORDS * repeats)
        require(passes and not tail, "incomplete vector reuse pass")
        # ECX counts down from VISITS to 1. Word zero's first run is
        # split between one leading update and repeats-1 trailing ones.
        same = VISITS - VISITS // repeats - int(repeats > 1)
        yield dict(case=f"depth-{depth}-reads-{reads}-shift-{shift}", depth=depth, extra_reads=reads,
                   shift=shift, repeats=repeats, passes=passes, visits=VISITS, same_word_pairs=same,
                   instructions=INSTRUCTIONS, loads=6 + VISITS * (1 + reads),
                   input_sha256=benchmark.sha(raw), expected_sha256=benchmark.sha(result))


def source_hash():
    digest = benchmark.sha(SOURCE.read_bytes())
    require(digest == SOURCE_SHA256, "different vector reuse assembly")
    return digest


def build(work):
    source_hash()
    files = {}
    raw, _ = fixture()
    obj = work / "vector-reuse.o"
    for spec in cases():
        name = spec["case"]
        flags = dict(DEPTH=spec["depth"], READS=spec["extra_reads"], SHIFT=spec["shift"], WORDS=WORDS, VISITS=VISITS)
        subprocess.run(["gcc", "-c", *(f"-D{k}={v}" for k, v in flags.items()), SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", work / name, obj], check=True)
        files[name] = benchmark.Case(work / name, raw, spec["expected_sha256"], INSTRUCTIONS)
    hashes = {k: benchmark.sha(v.binary.read_bytes()) for k, v in files.items()}
    require(model.fingerprint(hashes) == BINARY_SET, "different vector reuse binaries")
    return files


def identity():
    return loop_controls.identity(cases(), source_hash(), binaries_sha256=BINARY_SET,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


@cache
def geometry(shift):
    # Equal addresses can occur on different passes. The countdown
    # distinguishes one run from a wrap back to the same destination.
    def group(visit):
        return (VISITS - visit) >> shift

    return vector_update.update_geometry(start=START, index=INDEX, update=UPDATE, visits=VISITS,
                                         instructions=INSTRUCTIONS, offset=lambda i: 4 * (group(i) % WORDS),
                                         group=group)


def comparisons(rows, trials):
    """Keep the depth, adjacent repeat count and extra reads matched separately."""
    def ratio(a, b):
        return {arm: a[arm + "_ns"] / b[arm + "_ns"] for arm in ("native", "before", "current")}

    samples = defaultdict(list)
    for trial in trials:
        if trial["variant"] == "native":
            samples[trial["case"]].append(trial["cpu_ns"])

    ratios = []
    pairs = {"depth": [], "adjacent_repeats": []}
    for (depth, reads, shift), row in rows.items():
        one = rows[1, reads, shift]
        item = dict(case=row["case"], over_one_add=ratio(row, one),
                    over_zero_reads=ratio(row, rows[depth, 0, shift]), over_sweep=ratio(row, rows[depth, reads, 0]))
        if depth == 3:
            pairs["depth"].append((row, one))
        if shift:
            previous = rows[depth, reads, shift - 1]
            item["over_previous"] = ratio(row, previous)
            pairs["adjacent_repeats"].append((row, previous))
        ratios.append(item)

    def ordering(group):
        # A pair is stable only if all six native times are strictly separated.
        stable = []
        for a, b in group:
            x, y = samples[a["case"]], samples[b["case"]]
            if max(x) < min(y) or max(y) < min(x):
                stable.append((a, b))
        result = dict(pairs=len(group), stable=len(stable))
        for arm in ("before", "current"):
            key = arm + "_ns"
            result[arm] = dict(ties=sum(a[key] == b[key] for a, b in stable),
                               correct=sum((a[key] - b[key]) * (a["native_ns"] - b["native_ns"]) > 0
                                           for a, b in stable))
        return result

    return dict(comparisons=ratios, ordering={k: ordering(v) for k, v in pairs.items()})


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        depth, reads, shift = spec["depth"], spec["extra_reads"], spec["shift"]
        counts = geometry(shift)
        row = dict(spec, **counts, native_ns=native_ns, sampled_loads=counts["addresses"] * (1 + reads))
        vector_update.check_observations(row, observations, prices, loads=1 + reads, depth=depth,
                                         index=INDEX, update=UPDATE)
        rows[depth, reads, shift] = row
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    **comparisons(rows, data["rows"]))


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
