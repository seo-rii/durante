"""Vary cycle length at a fixed instruction count and fixed page allocation."""
import argparse
import gzip
from itertools import permutations
import json
import os
from pathlib import Path
from statistics import median
import struct
import subprocess
import tempfile

from experiments.locality import benchmark as b, score_native
from collect import require

HERE = Path(__file__).resolve().parent
WIDTHS = (12, 17, 20, 23)
LANES = (1, 2, 4)
ORDERS = tuple(permutations(b.ARMS))
INSTRUCTIONS = 27 + 7 * (1 << 23) + 6 * (1 << 20)


def expected(bits, lanes):
    # Jump 2^k steps on a full-period affine cycle modulo 2^bits by
    # squaring its affine map. The assembly executes 2^22 loads in all.
    mask = (1 << bits) - 1
    factor, increment = 0x9e3779c1, 0x6a09e621
    steps = (1 << 22) // lanes
    while steps > 1:
        increment = ((factor + 1) * increment) & mask
        factor = (factor * factor) & mask
        steps //= 2
    indices = [(factor * i + increment) & mask if i < lanes else i for i in range(4)]
    return struct.pack("<4I", *indices)


def cases():
    return [(bits, lanes, f"cycle-{bits}-{lanes}") for bits in WIDTHS for lanes in LANES]


def capture(args, work):
    require(bool(int(Path("/proc/self/personality").read_text(), 16) & 0x40000), "use setarch -R")
    os.sched_setaffinity(0, {args.cpu})
    host = b.overhead.host_identity(args.cpu)
    clients = {"v14": args.v14, "v15": args.client}
    paths = dict(drrun=args.drrun, core=args.drrun.parent.parent / "lib64/release/libdynamorio.so",
                 v14=args.v14, client=args.client)
    source = HERE / "footprint.S"
    binaries = {}
    for lanes in LANES:
        binary = work / f"walk{lanes}"
        # A one-step link puts GCC's random ccXXXXXX.o name in .symtab.
        # Use stable object names so previous and current runs bind the
        # identical ELF, including its non-executable sections.
        obj = binary.with_suffix(".o")
        subprocess.run(["gcc", f"-DCHAINS={lanes}", "-c", source, "-o", obj], check=True)
        subprocess.run(["gcc", "-static", "-nostdlib", "-no-pie", "-Wl,--build-id=none",
                        obj, "-o", binary], check=True)
        binaries[lanes] = binary
    meta = dict(cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"],
                clock=True, aslr_disabled=True, client_options=b.CLIENT,
                identity={k: b.sha(p.read_bytes()) for k, p in paths.items()},
                assembly=b.sha(source.read_bytes()),
                binaries={str(k): b.sha(p.read_bytes()) for k, p in binaries.items()})
    rows = []
    for bits, lanes, name, arm in schedule():
        fixture = b.Case(binaries[lanes], struct.pack("<I", (1 << bits) - 1),
                         b.sha(expected(bits, lanes)), INSTRUCTIONS)
        rows.append(b.measure(name, fixture, arm, args.drrun, clients, True, timeout=900))
    return dict(meta=meta, rows=rows)


def schedule():
    for trial in range(len(ORDERS)):
        items = list(enumerate(cases()))
        if trial % 2:
            items.reverse()
        for i, (bits, lanes, name) in items:
            for arm in ORDERS[(i + trial) % len(ORDERS)]:
                yield bits, lanes, name, arm


def score(data, model=None):
    header = data["meta"]
    early = header["identity"]["client"] == "e167071804dd6c39490086c5df7deaafcbc8c9e3375c51f576c6eace7a9a1627"
    require(header["assembly"] == b.sha((HERE / "footprint.S").read_bytes())
            and header["clock"] is True and header["aslr_disabled"] is True
            and header["client_options"] == ["-rep_bytes"], "unmatched footprint study")
    if model is not None:
        from . import default_model
        require(header["identity"] == model["engine"], "incompatible footprint client")
    seen = {name: {arm: [] for arm in b.ARMS} for _, _, name in cases()}
    for (_, lanes, name, arm), row in zip(schedule(), data["rows"], strict=True):
        require((row["case"], row["arm"]) == (name, arm)
                and all(type(row[k]) is int and row[k] > 0 for k in ("cpu_ns", "wall_ns")),
                "missing or reordered measurement")
        if arm != "native":
            require([row[k] for k in score_native.BASE] == [INSTRUCTIONS, 0, 0],
                    "different work at the same cycle count")
        if arm == "v15":
            f = score_native.all_features(row, early=early)
            active, inactive = ("serial", "parallel") if lanes == 1 else ("parallel", "serial")
            require(f[active + "_far"] > 0 and f[active + "_near"] == 0
                    and f[inactive + "_far"] == f[inactive + "_near"] == 0, "incorrect hop distance")
        seen[name][arm].append(row)
    result = {}
    for lanes in LANES:
        times, counters = {}, []
        for bits, chains, name in cases():
            if chains != lanes:
                continue
            group = seen[name]
            samples = [r["cpu_ns"] for r in group["native"]]
            counters.extend(score_native.all_features(r, early=early) for r in group["v15"])
            require(all(row == counters[-1] for row in counters[-len(ORDERS):]),
                    "unstable cycle counters")
            cell = times[str(8 << bits)] = {
                "min_ms": min(samples) / 1e6, "max_ms": max(samples) / 1e6, "median_ms": median(samples) / 1e6,
                **{k: counters[-1][k] for k in ("addresses", "regions", "indirect", "excess_x4")}}
            if model is not None:
                # The local host is separate from the native timing target.
                cell["estimated_reference_ms"] = default_model.estimate_ns(
                    default_model.terms(counters[-1]), model) / 1e6
        lo, hi = min(t["median_ms"] for t in times.values()), max(t["median_ms"] for t in times.values())
        # With equal features the best shared prediction for lo and hi
        # equalizes their relative errors at 2*lo*hi / (lo+hi).
        identical = all(c == counters[0] for c in counters)
        result[str(lanes)] = dict(active_bytes=times, identical=identical,
                                  minimum_worst_relative_error_pct=round(100 * (hi - lo) / (hi + lo), 2)
                                  if identical else None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--capture", action="store_true")
    actions.add_argument("--predict", action="store_true", help="apply frozen reference prices after capture")
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--archive", type=Path, default=HERE / "footprint.json.gz")
    for key in ("client", "v14", "drrun"):
        parser.add_argument("--" + key, type=Path)
    args = parser.parse_args()
    if args.capture:
        if args.archive.exists() or not all((args.client, args.v14, args.drrun)) or args.cpu is None:
            parser.error("supply new archive path, client, v14, drrun and cpu")
        with tempfile.TemporaryDirectory() as tmp:
            data = capture(args, Path(tmp))
        result = score(data)
        with args.archive.open("xb") as stream:
            stream.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    else:
        model = None
        if args.predict:
            from . import default_model
            model = default_model.read_model()
        result = score(json.loads(gzip.decompress(args.archive.read_bytes())), model)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
