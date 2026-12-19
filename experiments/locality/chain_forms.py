"""Measure how register choices affect recognition of the same dependent walk."""
import argparse
import gzip
import json
import os
from pathlib import Path
from statistics import median
import struct
import subprocess
import tempfile

from . import benchmark, default_model as model, footprint
from collect import require

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "chain_forms.S"
ARCHIVE = HERE / "chain_forms.json.gz"
FORMS = ("direct", "mask", "copy", "mask_copy", "reset")
WIDTHS = (13, 24)
STEPS = (1 << 21) + 1
INSTRUCTIONS = 21 + 7 * (1 << 24) + 5 * STEPS
ARMS = ("native", "plain", "clock")


def expected(bits, form):
    # Same affine map as footprint.S. Take one final step after 2^21
    # iterations to give a nonzero checksum even on the small cycle.
    at, = struct.unpack_from("<I", footprint.expected(bits, 2))
    value = 0 if form == "reset" else (0x9e3779c1 * at + 0x6a09e621) % (1 << bits)
    return struct.pack("<I", value)


def schedule():
    for trial in range(3):
        for number, form in enumerate(FORMS):
            for bits in (WIDTHS if trial % 2 == 0 else reversed(WIDTHS)):
                start = (number + trial) % len(ARMS)
                for arm in ARMS[start:] + ARMS[:start]:
                    yield trial, form, bits, arm


def capture(work, args):
    require(int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "use setarch -R")
    os.sched_setaffinity(0, {args.cpu})
    core = args.drrun.parent.parent / "lib64/release/libdynamorio.so"
    identity = {k: benchmark.sha(p.read_bytes()) for k, p in
                dict(client=args.client, drrun=args.drrun, core=core).items()}
    binaries = {}
    for number, form in enumerate(FORMS):
        obj = work / "walk.o"
        binaries[form] = work / form
        subprocess.run(["gcc", f"-DFORM={number}", "-c", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "--build-id=none", "-o", binaries[form], obj], check=True)
    host = benchmark.overhead.host_identity(args.cpu)
    meta = dict(cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"],
                aslr_disabled=True, client_options=benchmark.CLIENT, identity=identity,
                assembly=benchmark.sha(SOURCE.read_bytes()),
                binaries={k: benchmark.sha(p.read_bytes()) for k, p in binaries.items()})
    rows = []
    for trial, form, bits, arm in schedule():
        case = benchmark.Case(binaries[form], struct.pack("<I", (1 << bits) - 1),
                              benchmark.sha(expected(bits, form)), INSTRUCTIONS)
        row = benchmark.measure(form, case, "native" if arm == "native" else "v15",
                                args.drrun, {"v15": args.client}, arm == "clock", timeout=900)
        rows.append(dict(row, trial=trial, bits=bits, mode=arm))
    return dict(meta=meta, rows=rows)


def score(data, frozen):
    meta = data["meta"]
    require(meta["assembly"] == benchmark.sha(SOURCE.read_bytes())
            and meta["aslr_disabled"] is True and meta["client_options"] == ["-rep_bytes"]
            and set(meta["binaries"]) == set(FORMS) and len(set(meta["binaries"].values())) == len(FORMS)
            and meta["identity"] == {k: frozen["engine"][k] for k in ("client", "drrun", "core")},
            "different chain study")
    native, seen = {}, {}
    for key, row in zip(schedule(), data["rows"], strict=True):
        _, form, bits, arm = key
        require(tuple(row[k] for k in ("trial", "case", "bits", "mode")) == key
                and row["arm"] == ("native" if arm == "native" else "v15")
                and all(type(row[k]) is int and row[k] > 0 for k in ("cpu_ns", "wall_ns")),
                "missing or reordered trial")
        if arm == "native":
            native.setdefault((form, bits), []).append(row["cpu_ns"])
            continue
        features = model.features(row)
        require([features[k] for k in model.native.BASE] == [INSTRUCTIONS, 0, 0], "different exact work")
        require(seen.setdefault((form, bits), features) == features, "samples changed between runs")
    return {form: {str(4 << bits): dict(median_local_ms=median(native[form, bits]) / 1e6,
                   estimate_reference_ms=model.estimate_ns(seen[form, bits], frozen) / 1e6,
                   **{k: seen[form, bits][k] for k in ("serial_pairs", "serial_far", "parallel_pairs",
                                                       "addresses", "regions", "pressure_x128")})
                   for bits in WIDTHS} for form in FORMS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--client", type=Path)
    parser.add_argument("--drrun", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    frozen = model.read_model()
    if args.capture:
        if args.archive.exists() or not args.client or not args.drrun or args.cpu is None:
            parser.error("supply a new archive path, cpu, client and drrun")
        with tempfile.TemporaryDirectory() as work:
            data = capture(Path(work), args)
        result = score(data, frozen)
        with args.archive.open("xb") as stream:
            stream.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    else:
        result = score(json.loads(gzip.decompress(args.archive.read_bytes()), object_pairs_hook=model.unique), frozen)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
