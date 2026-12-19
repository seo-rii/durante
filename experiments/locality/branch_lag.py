"""Compare two branches with exact, disrupted and independent short periods."""
from functools import cache
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "branch_lag.S"
ARCHIVE = model.HERE / "branch-lag.json.gz"
SOURCE_SHA256 = "e854b6a7dceab2f5969611b466a4187aefe56ce28f39809e6cbbb2ab462a63ba"
BINARY_SHA256 = "019757f0c7e8fa1ad6785c750770cbede3eb85f755ab716012ecc19489ecf26b"
ROWS, ROUNDS = 65536, 96
VISITS = ROWS * ROUNDS
# Two tests and two arms. The last arm includes the back edge and
# executes one extra jump to the output routine on the very last visit.
INSTRUCTIONS = 15 + VISITS * (3 + 2 + 2 + 6) + 1 + 14
PATTERNS = ("repeat", "noisy", "phase", "first", "second", "random", "runs")
MOTIF = bytes((0, 1, 3, 0, 2, 1, 2, 3))


@cache
def fixture(pattern):
    """Reorder the same joint histogram without restarting at the wrap."""
    require(pattern in PATTERNS, "unknown lag pattern")
    rng = Random(735179)
    data = bytearray(MOTIF * (ROWS // 8))
    if pattern == "noisy":
        # Swap complementary symbols in successive halves of a tile.
        # One position per 32 differs from the original fixed phase.
        for start in range(0, ROWS, 64):
            i = start + rng.randrange(32)
            j = rng.choice([k for k in range(start + 32, start + 64) if data[k] == (data[i] ^ 3)])
            data[i], data[j] = data[j], data[i]
    elif pattern == "phase":
        for start in range(0, ROWS, 64):
            offset = rng.randrange(8)
            data[start:start + 64] = (MOTIF[offset:] + MOTIF[:offset]) * 8
    elif pattern in ("first", "second"):
        # Shuffle within each value of the flag that stays periodic.
        mask = 1 if pattern == "first" else 2
        for value in (0, mask):
            places = [i for i, x in enumerate(data) if x & mask == value]
            shuffled = [data[i] for i in places]
            rng.shuffle(shuffled)
            for i, x in zip(places, shuffled):
                data[i] = x
    elif pattern == "random":
        rng.shuffle(data)
    elif pattern == "runs":
        pieces = []
        for x in range(4):
            left = ROWS // 4
            while left:
                n = min(left, rng.randint(24, 112))
                pieces.append(bytes([x]) * n)
                left -= n
        rng.shuffle(pieces)
        data = b"".join(pieces)
    require(all(data.count(x) == ROWS // 4 for x in range(4)), "unbalanced lag input")
    return bytes(8 + 2 * x for x in data)


def cases():
    # Each of the four bytes occurs equally often. The four partition
    # sums are (8+12), (10+14), (8+10), (12+14) times that multiplicity.
    answer = benchmark.sha(pack("<4Q", *(k * (VISITS // 4) for k in (20, 24, 18, 26))))
    for pattern in PATTERNS:
        yield dict(case=pattern, pattern=pattern, visits=VISITS, instructions=INSTRUCTIONS,
                   input_sha256=benchmark.sha(fixture(pattern)), expected_sha256=answer)


@cache
def sample_plan():
    """Split targets into two common tests, a jump arm and two possible latches."""
    first, second, latches = [], [], []
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        visit, pos = divmod(target - 15, 13)
        if not 0 <= visit < VISITS:
            continue
        if pos < 3:
            first.append(visit % ROWS)
        elif 5 <= pos < 7:
            second.append(visit % ROWS)
        elif pos >= 7:
            latches.append(visit)
    fixed = dict(blocks=blocks, addresses=len(first), regions=len({i // 4096 for i in first}))
    return fixed, first, second, latches


def samples(pattern):
    data = fixture(pattern)
    fixed, first, second, latches = sample_plan()
    # Both back edges have distinct PCs. An exit changes the successor
    # only if an earlier target sampled the same copy of the counter.
    edges = ([data[i] & 2 for i in first], [data[i] & 4 for i in second], [], [])
    for visit in latches:
        edges[2 + bool(data[visit % ROWS] & 4)].append(visit != VISITS - 1)
    return dict(fixed, branch_pairs=sum(max(0, len(x) - 1) for x in edges),
                changes=sum(map(transitions, edges)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different lag assembly")


def build(work):
    check_source()
    binary = work / "branch-lag"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different lag binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["pattern"]), s["expected_sha256"], INSTRUCTIONS)
            for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        name = spec["case"]
        target = samples(spec["pattern"])
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                               "indirect", "excess_x4", *model.native.REP_LOCALITY)),
                    f"{name}: unexpected lag samples")
        old, new = observations["before"], observations["current"]
        rows[name] = dict(spec, **target, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                          current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
                          before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])

    comparisons = []
    for name, row in rows.items():
        if name != "random":
            ratio = {arm: rows["random"][arm + "_ns"] / row[arm + "_ns"] for arm in ("native", "before", "current")}
            comparisons.append(dict(pattern=name, random_over_pattern=ratio))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
