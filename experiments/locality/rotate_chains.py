"""Compare one and four rotate/add/xor chains outside self-loop blocks."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "rotate_chains.S"
ARCHIVE = model.HERE / "rotate-chains.json.gz"
SOURCE_SHA256 = "754cbf715e56795d9c641b0ca60ff7ac773140e4db17d0089faf328c757a6e75"
BINARIES = {
    "call-4-1": "17f51ee16e1b2d58f87b44db9827f0c085b3d1a2031348111a21e415ac227528",
    "call-4-4": "fcb6e89d60605ff58babcb59fa7c127e0a1fe0c9479f9d1f1adae7c16fc52e7b",
    "call-8-1": "271e3c11499ca8b71461da64cf4808f94f53cfd3437da4fe767183c6e31faaae",
    "call-8-4": "87011b5dda9f8856927da1a26c5e339b218956217ca1f86e036a39d977f0790c",
    "call-16-1": "06e0a312b0cfb0932090180235e3a05afc96b0717d6956c2cb86c8a151655539",
    "call-16-4": "7a7011f8104a3f721cbf24eae5c3a993d75480135e047ecff03df2167fa2fd25",
    "forward-4-1": "15b1bce057eff76c722d4899844a6f4c5faee876fbe6cd2ed739c3396891af12",
    "forward-4-4": "553184f2d4c4c348b328db9bd72b627f9a515cd67dc0ce1809bf1350eea31eae",
    "forward-8-1": "45160be119ab4b966254cf1bc4e066035072677b5831428adf55382b2ec28f47",
    "forward-8-4": "109fa5341fa1cc93d3bf78c85112e934ab258c322f637a4ce32b5230c4fc243c",
    "forward-16-1": "a740f06568f0e2ab213c7321921320ac1cc27b99921f24d3e94d92b884747796",
    "forward-16-4": "02b7001fc821f2623dcd6778a43b8ee545608c16071de4b7d8c9d291488c51f2",
}
LAYOUTS, STEPS = ("call", "forward"), (4, 8, 16)
UPDATES = 1 << 24
# The initial state and each successive endpoint after 2^22 more updates.
STATES = (0xB27C39D45A01E6F8, 0xD237561E8BFB3338, 0x0F53B41867122C24, 0x3D1E65541A7BD766, 0xFE0A95DDCCF2CA3E)


def cases():
    for layout, steps, chains in product(LAYOUTS, STEPS, (1, 4)):
        # CALL and RET cost two instructions, as do TEST and the forward
        # JZ. A separate DEC/JNZ block always closes the iteration.
        rounds = UPDATES // steps
        yield dict(case=f"{layout}-{steps}-{chains}", layout=layout, steps=steps, chains=chains,
                   rounds=rounds, instructions=6 + (3 * steps + 4) * rounds + 14,
                   input_sha256=benchmark.sha(b""), expected_sha256=benchmark.sha(pack("<4Q", *STATES[1:])))


@cache
def samples(layout, steps):
    span, rounds = 3 * steps + 4, UPDATES // steps
    forward, latch = 0, []
    for blocks, target in enumerate(sample_positions(6 + span * rounds + 14), 1):
        turn, pos = divmod(target - 6, span)
        if 0 <= turn < rounds:
            if pos >= span - 2:
                latch.append(turn != rounds - 1)
            elif layout == "forward":
                forward += 1
    # The forward guard is never taken. Only the latch can change.
    pairs = max(0, len(latch) - 1) + max(0, forward - 1)
    return dict(blocks=blocks, addresses=0, regions=0, branch_pairs=pairs, changes=transitions(latch))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different rotate assembly")


def build(work):
    check_source()
    files = {}
    seeds = [f"-DS{i}={x:#x}" for i, x in enumerate(STATES[:-1])]
    for spec in cases():
        name = spec["case"]
        binary = work / name
        obj = binary.with_suffix(".o")
        subprocess.run(["gcc", "-c", f"-DCALL={int(spec['layout'] == 'call')}", f"-DSTEPS={spec['steps']}",
                        f"-DCHAINS={spec['chains']}", f"-DROUNDS={spec['rounds']}", *seeds, SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARIES[name], f"different {name} binary")
        files[name] = benchmark.Case(binary, b"", spec["expected_sha256"], spec["instructions"])
    return files


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARIES.copy())


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        layout, steps = spec["layout"], spec["steps"]
        target = samples(layout, steps)
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and not work.get("write_evictions", 0)
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected rotate samples")
        old, new = observations["before"], observations["current"]
        rows[layout, steps, spec["chains"]] = dict(
            spec, **target, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
            current_ns=model.estimate_ns(new, prices), before_pressure_x128=old["pressure_x128"],
            current_pressure_x128=new["pressure_x128"])

    comparisons = []
    for layout, steps in product(LAYOUTS, STEPS):
        serial, parallel = rows[layout, steps, 1], rows[layout, steps, 4]
        ratios = {arm: serial[arm + "_ns"] / parallel[arm + "_ns"] for arm in ("native", "before", "current")}
        comparisons.append(dict(layout=layout, steps=steps, serial_over_parallel=ratios))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
