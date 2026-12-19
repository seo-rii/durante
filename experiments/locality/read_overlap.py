"""Cross two direct reads and an in-place update with two loop latch layouts."""
from functools import cache
from itertools import product
from math import comb
from random import Random
from struct import pack, pack_into
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "read_overlap.S"
ARCHIVE = model.HERE / "read-overlap.json.gz"
SOURCE_SHA256 = "13a60bf67619256fa3d7957fda6b11d938e2a25f266bacb140a91c6bfd69ad37"
BINARY_SHA256 = {
    "taken": "9aaa01ae1ac3f5177e2da601c47d350d09b2b75b30b0e1cc2cbd6d7831078335",
    "fallthrough": "75a81806bc26132f21b45973f4246b5069a45e3347b9a1213fd6a2e1543a90ff",
}
BRANCHES = ("taken", "fallthrough")
SIZES = (256, 2048, 8192)
CAPACITY = max(SIZES)
SEPARATION = 4 * CAPACITY + 64
LAYOUTS = ("forward", "opposed", "same", "ahead", "behind")
VISITS = 1 << 25
MASK = (1 << 32) - 1


def span(words):
    # Four instructions start a pass and two finish it. Each update
    # takes six. The last update skips the three-instruction latch.
    return 4 + 6 * words + 3 * (words - 1) + 2


@cache
def initial(words):
    rng = Random(581293)
    left = tuple(rng.getrandbits(32) for _ in range(words + 2))
    right = tuple(rng.getrandbits(32) for _ in range(words))
    return left, right


def fixture(words, layout):
    """Use the same values in the same logical order for both disjoint reads."""
    require(words in SIZES and VISITS % words == 0 and layout in LAYOUTS, "invalid read overlap cell")
    left, right = initial(words)
    offset = dict(forward=SEPARATION, opposed=SEPARATION + 4 * (words - 1), same=0, ahead=4, behind=-4)
    step = -4 if layout == "opposed" else 4
    data = bytearray(64 + SEPARATION + 4 * CAPACITY)
    pack_into("<IIii", data, 0, words, VISITS // words, offset[layout], step)
    pack_into(f"<{words + 2}I", data, 60, *left)
    pack_into(f"<{words}I", data, 64 + SEPARATION, *(right[::-1] if step < 0 else right))
    return bytes(data)


@cache
def output(words, layout, passes):
    """Compute x[i] += 2*y[i] modulo 2**32, including the two fixed guards."""
    left, right = initial(words)
    if layout in ("forward", "opposed"):
        values = [x + 2 * passes * y for x, y in zip(left[1:-1], right, strict=True)]
    elif layout == "same":
        factor = pow(3, passes, 1 << 32)
        values = [x * factor for x in left[1:-1]]
    else:
        # Ahead reads the old next word, so each pass applies I + 2*S
        # for a shift S towards the next word. Behind reads the just
        # updated previous word and solves (I - 2*S) new = old with the
        # opposite shift. In both expansions terms k >= 32 vanish.
        require(layout in ("ahead", "behind"), "unknown neighboring read")
        ahead = layout == "ahead"
        factors = [(comb(passes if ahead else passes + k - 1, k) << k) & MASK for k in range(32)]
        values = []
        for i in range(1, words + 1):
            window = left[i:i + 32] if ahead else left[max(0, i - 31):i + 1][::-1]
            values.append(sum(a * b for a, b in zip(window, factors)))
    return pack(f"<{words + 2}I", left[0], *(v & MASK for v in values), left[-1])


def cases():
    for i, (words, layout) in enumerate(product(SIZES, LAYOUTS)):
        passes = VISITS // words
        shared = dict(words=words, layout=layout, visits=VISITS, passes=passes,
                      instructions=13 + passes * span(words) + 10,
                      input_sha256=benchmark.sha(fixture(words, layout)),
                      expected_sha256=benchmark.sha(output(words, layout, passes)))
        # Keep matched inputs together and alternate which binary goes first.
        for branch in (BRANCHES if i % 2 == 0 else BRANCHES[::-1]):
            yield dict(case=f"{branch}-{words}-{layout}", branch=branch, **shared)


@cache
def samples(words, branch):
    """The body uses history slot 16, the pass exit slot 19 or 21.

    Reversing the condition complements the sampled inner decisions.
    In both binaries the pointer latch has an unconditional jump.
    """
    require(branch in BRANCHES, "invalid latch layout")
    length, passes = span(words), VISITS // words
    updates, outer = [], []
    latches = 0
    for blocks, target in enumerate(sample_positions(13 + passes * length + 10), 1):
        turn, pos = divmod(target - 13, length)
        if 0 <= turn < passes and pos >= 4:
            if pos >= length - 2:
                outer.append(turn + 1 < passes)
            else:
                index, part = divmod(pos - 4, 9)
                if part < 6:
                    more = index + 1 < words
                    updates.append(more if branch == "taken" else not more)
                else:
                    latches += 1
    counts = dict(blocks=blocks, branch_pairs=sum(max(0, len(edge) - 1) for edge in (updates, outer)),
                  changes=transitions(updates) + transitions(outer))
    return counts, len(updates), latches, sum(updates)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different read overlap assembly")


def build(work):
    check_source()
    obj = work / "read-overlap.o"
    files = {}
    for i, branch in enumerate(BRANCHES):
        binary = work / f"read-overlap{i}"
        subprocess.run(["gcc", "-c", f"-DCAPACITY={CAPACITY}", f"-DFALLTHROUGH={i}", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        image = binary.read_bytes()
        require(len(image) == 5120 and benchmark.sha(image) == BINARY_SHA256[branch],
                f"different {branch} read overlap binary")
        files[branch] = binary
    return {s["case"]: benchmark.Case(files[s["branch"]], fixture(s["words"], s["layout"]),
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
        counts, updates, latches, taken = samples(spec["words"], spec["branch"])
        row = dict(spec, **counts, sampled_updates=updates, sampled_latches=latches,
                   sampled_update_taken=taken, native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in counts.items())
                    and not any(work[k] for k in ("divides", "serial_pairs", "parallel_pairs", "indirect")),
                    f"{spec['case']}: unexpected read overlap samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("pressure_x128", "load_delay_x4", "addresses", "regions"):
                row[arm + "_" + key] = work[key]
        rows[spec["branch"], spec["words"], spec["layout"]] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    # Compare directions at fixed footprint. Behind and ahead also keep
    # the footprint fixed while reversing the immediate store dependence.
    comparisons = []
    for branch, n in product(BRANCHES, SIZES):
        ref = branch, n, "forward"
        comparisons.append(dict(branch=branch, words=n, opposed_over_forward=ratio((branch, n, "opposed"), ref),
                                same_over_forward=ratio((branch, n, "same"), ref),
                                ahead_over_forward=ratio((branch, n, "ahead"), ref),
                                behind_over_ahead=ratio((branch, n, "behind"), (branch, n, "ahead"))))
    matched = [dict(words=n, layout=a, taken_over_fallthrough=ratio(("taken", n, a), ("fallthrough", n, a)))
               for n, a in product(SIZES, LAYOUTS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, matched=matched)


def main():
    stream.run(__doc__, ARCHIVE, build, capture, score)


if __name__ == "__main__":
    main()
