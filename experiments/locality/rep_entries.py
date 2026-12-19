"""Vary REP entry counts at fixed total bytes on hot buffers.

For each input a same-length NOP leaves the destination untouched. Its
bytes_per_rep is the matching input size, while entries and total_bytes
are zero. The zero-length REP executes as often as the shortest transfer.
Local wait4 observations include startup and output and never set a price.
"""
import argparse
import json
import os
from pathlib import Path
from statistics import median
from struct import pack
import subprocess
import tempfile

from . import benchmark, default_model as model, independent, revision
from collect import require

SOURCE = model.HERE / "rep_entries.S"
ARCHIVE = model.HERE / "rep_entries.json.gz"
BINARY = {
    "movsb": "1e5aea111980bd9d64102535ec8ab6d114ef2adc073af878c63ad4b2e9fcd05e",
    "nop_b": "07d6d470b84e64fbc04026aa3c5eeb4d724e753fe300dbeb36b35b63ae85726f",
    "stosb": "9de00c33dfec200e63fd9f01b2ea7c0ef8cfec7e4e6952653bd411d9f903f9ca",
    "movsq": "0fca2e3df27a864786f8ae3970269120ae6260042d61584c19d19e54e53fde00",
    "nop_q": "92aa835a54c958a24c824051a0f0f83acbe75c2917c37d88e26608d9cc9b4071",
    "stosq": "e64962c47c44e33c0c3cdd055d7bd4f190db83231547f4cb51e31cfda3b4c55e",
}
SIZES = (0, 16, 64, 256, 2048, 8192)
LIMIT = max(SIZES)
TOTAL = 64 << 20
REPEATS = 7


def cases():
    source = b"".join(pack("<Q", i) for i in range(1, LIMIT // 8 + 1))
    for size in SIZES:
        iterations = TOTAL // (size or 16)
        # Fixed setup and output, four instructions per initialized word,
        # six per iteration including one NOP or REP even with RCX = 0.
        instructions = 32 + 4 * (LIMIT // 8) + 6 * iterations
        input_sha256 = benchmark.sha(pack("<II", size, iterations))
        prefixes = {"movs": source[:size], "stos": b"\xa5" * size, "nop_": b""}
        for op in BINARY:
            entries = 0 if op.startswith("nop") else iterations
            output = prefixes[op[:-1]].ljust(LIMIT + 8, b"\xff")
            yield dict(case=f"{op}-{size}", operation=op, bytes_per_rep=size, iterations=iterations,
                       entries=entries, instructions=instructions, input_sha256=input_sha256,
                       expected_sha256=benchmark.sha(output))


def schedule():
    specs = list(cases())
    for turn in range(REPEATS + 2):
        for i, spec in enumerate(specs):
            # Balance which client comes first across both sizes and opcodes.
            first, second = ("v14", "v15") if (i + i // len(BINARY)) % 2 else ("v15", "v14")
            yield turn, spec, {2: first, 6: second}.get(turn, "native")


def identity():
    return dict(source_commit=model.NEW_SOURCE, engine=revision.engine(), model_sha256=model.FROZEN_SHA256,
                source_sha256=benchmark.sha(SOURCE.read_bytes()), binary_sha256=BINARY.copy(),
                cases_sha256=model.fingerprint(list(cases())), native_repeats=REPEATS,
                client_options=benchmark.CLIENT.copy(), clock=False, aslr_disabled=True)


def build(work):
    files = {}
    for op, expected in BINARY.items():
        target = work / op
        obj = target.with_suffix(".o")
        shift = 3 if op.endswith("q") else 0
        subprocess.run(["gcc", f"-DLIMIT={LIMIT}", f"-DOP={op}", f"-DSHIFT={shift}",
                        f"-DNOP={int(op.startswith('nop'))}", "-c", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-o", target, obj], check=True)
        require(benchmark.sha(target.read_bytes()) == expected, "different REP entry binary")
        files[op] = target
    # Apart from the object filename in the ELF symbol table, each pair
    # must differ only in the bytes of one instruction at the same offset.
    for op, opcode in (("movsb", b"\xf3\xa4"), ("stosb", b"\xf3\xaa"),
                       ("movsq", b"\xf3\x48\xa5"), ("stosq", b"\xf3\x48\xab")):
        control = "nop_" + op[-1]
        nop = b"\x66\x90" if op.endswith("b") else b"\x0f\x1f\xc0"
        image = files[op].read_bytes().replace(f"{op}.o".encode(), f"{control}.o".encode())
        require(image.count(opcode) == 1 and image.replace(opcode, nop) == files[control].read_bytes(),
                "unmatched NOP control")
    return files


def capture(args, files):
    os.sched_setaffinity(0, {args.cpu})
    meta = identity()
    clients = {"v14": args.v14, "v15": args.client}
    independent.verify_installation(args, clients, meta["engine"])
    host = benchmark.overhead.host_identity(args.cpu)
    rows = []
    for turn, spec, arm in schedule():
        stdin = pack("<II", spec["bytes_per_rep"], spec["iterations"])
        require(benchmark.sha(stdin) == spec["input_sha256"], "different REP input")
        case = benchmark.Case(files[spec["operation"]], stdin, spec["expected_sha256"])
        row = benchmark.measure(spec["case"], case, arm, args.drrun, clients, False, keep_entries=True)
        rows.append(dict(row, turn=turn))
    independent.verify_installation(args, clients, meta["engine"])
    return dict(meta=meta, cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"], rows=rows)


def check_work(row, spec):
    expected = dict(instructions=spec["instructions"], movs_bytes=0, stos_bytes=0,
                    movs_entries=0, stos_entries=0)
    if not spec["operation"].startswith("nop"):
        op = spec["operation"][:-1]
        expected[op + "_bytes"] = spec["bytes_per_rep"] * spec["entries"]
        expected[op + "_entries"] = spec["entries"]
    require(model.exact_object({k: row[k] for k in expected}, expected), "wrong REP work")


def score(data):
    require(set(data) == {"meta", "cpu", "model", "kernel", "rows"}
            and model.exact_object(data["meta"], identity()), "different REP entry experiment")
    require(type(data["cpu"]) is int and data["cpu"] >= 0
            and all(isinstance(data[k], str) and data[k] for k in ("model", "kernel")), "invalid host")
    base = {"case", "arm", "turn", "cpu_ns", "wall_ns"}
    exact = base.union(model.native.BASE, model.native.REP_ENTRIES)
    fields = {"native": base, "v14": exact, "v15": exact | {"activity", "locality", "rep_locality"}}
    times, observations = {}, {}
    for (turn, spec, arm), row in zip(schedule(), data["rows"], strict=True):
        name = spec["case"]
        require(set(row) == fields[arm] and row["case"] == name and row["arm"] == arm
                and type(row["turn"]) is int and row["turn"] == turn, "different REP schedule or fields")
        require(all(type(row[k]) is int and 0 < row[k] < 2**64 for k in ("cpu_ns", "wall_ns")),
                "invalid REP timing")
        times.setdefault((name, arm), []).append(row["cpu_ns"])
        if arm != "native":
            check_work(row, spec)
        if arm == "v15":
            work = model.features(row)
            require(work["blocks"] > 0 and not any(work[k] for k in model.native.REP_LOCALITY),
                    "expected sampled hot REP buffers")
            observations[name] = work

    # MOVS adds a static read even with RCX = 0. STOS and the register
    # NOP have no read. Neither width changes the sample schedule.
    for size in SIZES:
        samples = {op: observations[f"{op}-{size}"] for op in BINARY}
        p = {op: sample["pressure_x128"] for op, sample in samples.items()}
        require(len({sample["blocks"] for sample in samples.values()}) == 1
                and p["movsb"] == p["movsq"] > p["stosb"] == p["stosq"] == p["nop_b"] == p["nop_q"] > 0,
                "inconsistent REP and NOP pressure")

    prices = model.read_model()
    results = []
    for spec in cases():
        name = spec["case"]
        work = observations[name]
        native = times[name, "native"]
        result = dict(case=name, operation=spec["operation"], bytes_per_rep=spec["bytes_per_rep"],
                      iterations=spec["iterations"], entries=spec["entries"],
                      pressure_x128=work["pressure_x128"],
                      total_bytes=work["movs_bytes"] + work["stos_bytes"], instructions=work["instructions"],
                      native_ns=median(native), native_range_ns=[min(native), max(native)],
                      v14_cpu_ns=times[name, "v14"][0], v15_cpu_ns=times[name, "v15"][0],
                      predicted_ns=model.estimate_ns(work, prices))
        if spec["entries"]:
            control = f"nop_{spec['operation'][-1]}-{spec['bytes_per_rep']}"
            # Pair the seven native runs by turn before taking the median.
            pairs = zip(native, times[control, "native"], strict=True)
            baseline = model.estimate_ns(observations[control], prices)
            result.update(control_case=control, native_minus_nop_ns=median(a - b for a, b in pairs),
                          predicted_minus_nop_ns=result["predicted_ns"] - baseline)
        results.append(result)
    return dict(host=data["model"], cpu=data["cpu"], launches=len(data["rows"]),
                native_repeats=REPEATS, cases=results)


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
