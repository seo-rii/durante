"""Check whether moving a repeating workload past the sampling grid changes the estimate.

Each cycle has a regular half and a shuffled half with identical byte
frequencies. Rotate the *whole* input. Within each family the loop executes
exactly the same number of instructions and computes the same four sums.
"""
from functools import lru_cache
from random import Random
from statistics import median
from struct import pack

from . import benchmark, branch_circuit, default_model as model, loop_controls, phase_stability, stream
from collect import require


ARCHIVE = model.HERE / "phase-rotation.json.gz"
BINARIES = "975451b42c88137c057b6bd4007ad960839e4d72ad5252d8a08aedf20963fc71"
# One 300,000-byte cycle takes 4,200,000 instructions. Include
# shorter divisors, nearby lengths and more distant lengths.
PILOT = (75_000, 100_000, 150_000, 200_000, 288_000, 300_000, 312_000, 400_000, 600_000)
# Keep the first hardware runs of the binary-sized cycles separate.
EXTRA = tuple(k << 10 for k in (32, 48, 64, 80, 96, 128, 192, 256, 320, 384, 512))
LENGTHS = PILOT + EXTRA
ROTATIONS = 12


@lru_cache(maxsize=len(LENGTHS))
def cycle(length):
    regular = bytes((8, 10, 14, 12)) * (length // 8)
    shuffled = bytearray(regular)
    Random(14105 + length).shuffle(shuffled)
    return regular + bytes(shuffled)


def rotated(length, index):
    offset = index * length // ROTATIONS
    raw = cycle(length)
    return raw[offset:] + raw[:offset]


def visits(length):
    return 12_000_000 // length * length


def cases():
    for n in LENGTHS:
        count = visits(n)
        # Bit 1 partitions 8+12 vs 10+14. Bit 2 partitions 8+10 vs 12+14.
        answer = pack("<4Q", *(count // 4 * k for k in (20, 24, 18, 26)))
        for j in range(ROTATIONS):
            yield dict(case=f"rotate-{n}-{j}", length=n, rotation=j, visits=count,
                       input_sha256=benchmark.sha(rotated(n, j)), expected_sha256=benchmark.sha(answer),
                       instructions=15 + 14 * count + 14)


def build(work):
    binaries = {n: work / f"cells{n}" for n in LENGTHS}
    for n, binary in binaries.items():
        branch_circuit.assemble(binary, n, visits(n))
    hashes = [(n, benchmark.sha(binary.read_bytes())) for n, binary in binaries.items()]
    require(model.fingerprint(hashes) == BINARIES, "different rotating branch binaries")
    return {s["case"]: benchmark.Case(binaries[s["length"]], rotated(s["length"], s["rotation"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    branch_circuit.check_source()
    return loop_controls.identity(cases(), branch_circuit.SOURCE_SHA256, binaries_sha256=BINARIES,
                                  prior=(phase_stability.BEFORE, phase_stability.BEFORE_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def span(values):
    return round(100 * (max(values) - min(values)) / median(values), 5)


def score(data):
    prices = model.read_model()
    rows = []
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        raw = rotated(spec["length"], spec["rotation"])
        exact = branch_circuit.count_samples(raw, spec["visits"])
        row = dict(spec, **exact, native_ns=native_ns)
        for client, work in observations.items():
            counts = {k: work[k] for k in exact}
            counts["changes"] += work["periodic_changes"]
            require(counts == exact and not work["serial_pairs"] and not work["parallel_pairs"],
                    "changed sample positions or raw branch counts")
            row[client + "_ns"] = model.estimate_ns(work, prices)
        rows.append(row)
    spans = {arm: [span([r[arm + "_ns"] for r in rows if r["length"] == n]) for n in LENGTHS]
             for arm in ("before", "current", "native")}
    return loop_controls.comparison(data, rows, lengths=list(LENGTHS), span_pct=spans,
                                    pilot_worst={k: max(v[:len(PILOT)]) for k, v in spans.items()},
                                    extra_worst={k: max(v[len(PILOT):]) for k, v in spans.items()},
                                    worst_span_pct={k: max(v) for k, v in spans.items()},
                                    median_span_pct={k: median(v) for k, v in spans.items()})


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
