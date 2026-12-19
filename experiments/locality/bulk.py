"""Vary the active REP footprint at equal work on one local CPU.

Each full-process wait4 reading includes startup, the same initial touch
of both arrays, and a fixed output pass. No local time enters the model.
"""
import argparse
import json
import os
from pathlib import Path
from statistics import median
from struct import pack
import subprocess
import tempfile

from . import benchmark, default_model as model, independent, revision, stream
from collect import require

SOURCE = model.HERE / "bulk.S"
ARCHIVE = model.HERE / "bulk.json.gz"
BINARY = {"movs": "624d9fdd1d19da3b69310c9552a0837c2f0057ece9dbe865e6c29443df7f136a",
          "stos": "add0f5d6d4c5d3db99e00225f2d87822314e01cd0a18c7f320f6d69cca13f3ec"}
PAGE = 4096
BLOCK = 2 * PAGE
LIMIT = stream.WORDS * 4  # Same maximum span per array as the stride control.
FOOTPRINTS = (BLOCK, 64 << 10, 1 << 20, 8 << 20, LIMIT)
TOTAL = 512 << 20
REPEATS = 7
# The touch and gather loops each cost eight instructions per page.
# Each eight-instruction transfer loop counts the REP entry exactly once.
INSTRUCTIONS = 35 + 16 * (LIMIT // PAGE) + 8 * (TOTAL // BLOCK)


def cases():
    for size in FOOTPRINTS:
        for op in BINARY:
            # Each active page has the same marker at both ends. Check
            # every page, including the inactive part of the destination.
            markers = b"".join(pack("<H", page if op == "movs" else 0xa5a5) * 2
                               for page in range(1, size // PAGE + 1))
            output = markers + b"\xff" * (4 * ((LIMIT - size) // PAGE))
            yield dict(case=f"{op}-{size}", operation=op, bytes_per_array=size,
                       input_sha256=benchmark.sha(pack("<I", size)), expected_sha256=benchmark.sha(output))


def schedule():
    # Separate the two instrumented executions. Rotate the execution
    # order across inputs to put each client first on half of them.
    specs = list(cases())
    for turn in range(REPEATS + 2):
        for i, spec in enumerate(specs):
            first, second = ("v14", "v15") if i % 4 in (0, 3) else ("v15", "v14")
            yield turn, spec, {2: first, 6: second}.get(turn, "native")


def identity():
    return dict(source_commit=model.NEW_SOURCE, engine=revision.engine(), model_sha256=model.FROZEN_SHA256,
                source_sha256=benchmark.sha(SOURCE.read_bytes()), binary_sha256=BINARY.copy(),
                cases_sha256=model.fingerprint(list(cases())), instructions=INSTRUCTIONS, total_bytes=TOTAL,
                bytes_per_rep=BLOCK, native_repeats=REPEATS, client_options=benchmark.CLIENT,
                clock=False, aslr_disabled=True)


def build(work):
    files = {}
    for op, expected in BINARY.items():
        target = work / op
        obj = target.with_suffix(".o")
        subprocess.run(["gcc", f"-DSTORE={int(op == 'stos')}", f"-DLIMIT={LIMIT}", f"-DTOTAL={TOTAL}",
                        "-c", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-o", target, obj], check=True)
        require(benchmark.sha(target.read_bytes()) == expected, "different REP binary")
        files[op] = target
    return files


def capture(args, files):
    os.sched_setaffinity(0, {args.cpu})
    meta = identity()
    clients = {"v14": args.v14, "v15": args.client}
    independent.verify_installation(args, clients, meta["engine"])
    host = benchmark.overhead.host_identity(args.cpu)
    rows = []
    for turn, spec, arm in schedule():
        # benchmark's instruction oracle assumes zero REP bytes for
        # custom cases. Check both counters against our own oracle below.
        case = benchmark.Case(files[spec["operation"]], pack("<I", spec["bytes_per_array"]),
                              spec["expected_sha256"])
        row = benchmark.measure(spec["case"], case, arm, args.drrun, clients, False)
        rows.append(dict(row, turn=turn))
    independent.verify_installation(args, clients, meta["engine"])
    return dict(meta=meta, cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"], rows=rows)


def score(data):
    require(set(data) == {"meta", "cpu", "model", "kernel", "rows"}
            and model.exact_object(data["meta"], identity()), "different REP experiment")
    require(type(data["cpu"]) is int and data["cpu"] >= 0
            and all(isinstance(data[k], str) and data[k] for k in ("model", "kernel")), "invalid host")
    base = {"case", "arm", "turn", "cpu_ns", "wall_ns"}
    exact = base.union(model.native.BASE)
    fields = {"native": base, "v14": exact, "v15": exact | {"activity", "locality", *model.native.REP_FIELDS}}
    times, observations = {}, {}
    for (turn, spec, arm), row in zip(schedule(), data["rows"], strict=True):
        name = spec["case"]
        require(set(row) == fields[arm] and row["case"] == name and row["arm"] == arm
                and type(row["turn"]) is int and row["turn"] == turn, "different REP schedule or fields")
        require(all(type(row[k]) is int and 0 < row[k] < 2**64 for k in ("cpu_ns", "wall_ns")),
                "invalid REP timing")
        times.setdefault((name, arm), []).append(row["cpu_ns"])
        if arm != "native":
            expected = dict(instructions=INSTRUCTIONS, movs_bytes=0, stos_bytes=0)
            expected[spec["operation"] + "_bytes"] = TOTAL
            require(model.exact_object({k: row[k] for k in expected}, expected), "wrong REP work")
        if arm == "v15":
            observations[name] = model.features(row)
            require(observations[name]["blocks"] > 0, "missing activity samples")
            for op in ("movs", "stos"):
                entries = TOTAL // BLOCK if op == spec["operation"] else 0
                require(row[op + "_entries"] == entries, "wrong REP entry count")

    prices = model.read_model()
    results = []
    for spec in cases():
        name = spec["case"]
        work = observations[name]
        native = times[name, "native"]
        op = spec["operation"]
        size = spec["bytes_per_array"]
        # For these regular power-of-two rings, only the first sweep
        # up to a threshold can precede the first span crossing.
        for suffix, span in (("wide", 1 << 20), ("stream", 16 << 20)):
            expected = TOTAL - span if size > span else 0
            require(work[op + "_" + suffix + "_bytes"] == expected, "wrong REP span count")
        results.append(dict(case=name, operation=spec["operation"], bytes_per_array=spec["bytes_per_array"],
                            native_ns=median(native), native_range_ns=[min(native), max(native)],
                            v14_cpu_ns=times[name, "v14"][0], v15_cpu_ns=times[name, "v15"][0],
                            wide_bytes=work[op + "_wide_bytes"], stream_bytes=work[op + "_stream_bytes"],
                            without_motion_ns=model.estimate_ns(work, {"prices": prices["prices"]}),
                            predicted_ns=model.estimate_ns(work, prices), regions=work["regions"],
                            pressure_x128=work["pressure_x128"]))
    return dict(host=data["model"], cpu=data["cpu"], launches=len(data["rows"]), native_repeats=REPEATS,
                instructions=INSTRUCTIONS, bytes_per_rep=BLOCK, total_bytes=TOTAL, cases=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true")
    mode.add_argument("--verify-build", action="store_true")
    for arg in ("client", "v14", "drrun"):
        parser.add_argument("--" + arg, type=Path)
    parser.add_argument("--cpu", type=int)
    args = parser.parse_args()
    if args.capture or args.verify_build:
        if args.capture and (args.cpu is None or not all((args.client, args.v14, args.drrun))
                             or args.archive.exists()):
            parser.error("supply --cpu --drrun --v14 --client and an unused --archive")
        with tempfile.TemporaryDirectory() as tmp:
            files = build(Path(tmp))
            if args.verify_build:
                return
            data = capture(args, files)
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
