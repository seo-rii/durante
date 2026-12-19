"""Compare one ordinary measurement with native CPU under two process page policies."""
import argparse
from collections import Counter
import ctypes
from itertools import product
import json
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile

from . import benchmark, default_model as model, independent, revision
from collect import require, uint

ARCHIVE = model.HERE / "page-policy.json.gz"
SIZES = (1, 2, 4, 8, 16, 32, 64)
MODES = ("zeros", "negative", "constant", "read-negative", "read-constant")
INITIAL = (0, -1, 1000000007, -1, 1000000007)
CPP = ("-std=gnu++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror", "-pedantic", "table.cpp")
COMMANDS = {"gcc": ("g++", *CPP), "clang": ("clang++-16", *CPP),
            "rust": ("rustc", "--edition", "2024", "-O", "-Dwarnings", "table.rs")}
BINARIES = {"gcc": "e49bda51fd9c3edff3e4c271c15f9c458a35a6d5e1e2d5d6d1e73c55569a5437",
            "clang": "7fc182a385a2d41f4a3a9cf262da28461df4ff4ecda54875e7922fbe9991d596",
            "rust": "845289f0832e6985f63b4cc3dcfeafad953a2ad03ca67c490b09926f9802139c"}
SOURCES = {"cpp": "7bde1901ecddcd85c51503af9e46f84960d1eb46860b9dbb5c9d9168e2ac766a",
           "rs": "e2fd02f76ed04b01536479909a0c49fa3ef4abe8d0165e994e0ac58dbaa4473b"}
COUNTERS = (*model.native.BASE, *model.native.REP_FIELDS, "locality", "activity")
NATIVE = ("user_ns", "system_ns", "minor_faults", "major_faults")
TURNS = 6


def inputs():
    # A few updates with repetitions. Compute the answer from multiplicities
    # without allocating the array or depending on either implementation.
    indices = random.Random(817).choices(range(1 << 30), k=62)
    indices.extend(indices[:2])
    queries = " ".join(map(str, indices))
    for compiler, kind, size in product(BINARIES, range(len(MODES)), SIZES):
        n = size << 18
        counts = Counter(index % n for index in indices)
        answer = INITIAL[kind] * len(indices) + sum(h * (h + 1) // 2 for h in counts.values())
        if kind >= 3:
            answer += INITIAL[kind] * n + len(indices)
        data = f"{kind} {n:08d}\n{queries}\n".encode()
        yield f"{compiler}/{MODES[kind]}/{size}", compiler, data, benchmark.sha(f"{answer}\n".encode())


def contract():
    registration = [(name, compiler, benchmark.sha(data), answer) for name, compiler, data, answer in inputs()]
    return dict(schema=1, source_commit=model.NEW_SOURCE, model_sha256=model.FROZEN_SHA256,
                thp="always", engine_options=benchmark.ENGINE, client_options=benchmark.CLIENT,
                aslr_disabled=True, clock=True, turns=TURNS, binaries=BINARIES, sources=SOURCES,
                inputs_sha256=model.fingerprint(registration),
                **{k: revision.engine()[k] for k in ("drrun", "core", "client")})


def schedule():
    # Balance which policy goes first for each input. Native timing is
    # independent of the two instrumented passes at the ends of the study.
    rng = random.Random(817)
    labels = list(enumerate(name for name, *_ in inputs()))
    for turn in range(TURNS):
        rng.shuffle(labels)
        arms = ("native", "v15") if not turn else ("v15", "native") if turn == TURNS - 1 else ("native",)
        for index, case in labels:
            for arm in arms:
                for disabled in ((True, False) if (index + turn) % 2 == 0 else (False, True)):
                    yield turn, case, arm, disabled


def build(directory):
    for ext, digest in SOURCES.items():
        source = (model.HERE / f"page_policy.{ext}").read_bytes()
        require(benchmark.sha(source) == digest, "different page policy source")
        (directory / f"table.{ext}").write_bytes(source)
    for compiler, cmd in COMMANDS.items():
        subprocess.run([*cmd, "-o", compiler], cwd=directory, check=True, timeout=90)
        require(benchmark.sha((directory / compiler).read_bytes()) == BINARIES[compiler],
                f"different {compiler} output")
    return {name: benchmark.Case(directory / compiler, data, answer)
            for name, compiler, data, answer in inputs()}


def native(case):
    with tempfile.TemporaryFile() as stdin:
        stdin.write(case.stdin)
        stdin.seek(0)
        run = benchmark.overhead.run_timed([case.binary], timeout=60, stdin=stdin, page_faults=True)
    require(not benchmark.overhead.process_error(run) and benchmark.sha(run["stdout"]) == case.stdout_sha256,
            "failed native page policy run")
    usage = run["metrics"]
    return dict(cpu_ns=round(usage["cpu_seconds"] * 1e9), wall_ns=round(usage["wall_seconds"] * 1e9),
                user_ns=round(usage["user_seconds"] * 1e9), system_ns=round(usage["system_seconds"] * 1e9),
                minor_faults=usage["minor_faults"], major_faults=usage["major_faults"])


def capture(args):
    paths = dict(client=args.client, drrun=args.drrun, core=args.drrun.parent.parent / "lib64/release/libdynamorio.so")
    pinned = contract()
    require(all(benchmark.sha(p.read_bytes()) == pinned[k] for k, p in paths.items()), "different page test engine")
    require(int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "use setarch -R")
    policy = Path("/sys/kernel/mm/transparent_hugepage/enabled")
    require("[always]" in policy.read_text().split(), "requires an existing always-enabled THP host")
    os.sched_setaffinity(0, {args.cpu})
    machine = benchmark.overhead.host_identity(args.cpu)
    host = dict(cpu=args.cpu, processor=machine["cpu"]["model name"], kernel=machine["kernel"])
    # Linux PR_{SET,GET}_THP_DISABLE. This dedicated capture process
    # controls its children across exec. Never change a system setting.
    libc = ctypes.CDLL(None, use_errno=True)

    def set_policy(disable):
        require(libc.prctl(41, int(disable), 0, 0, 0) == 0 and libc.prctl(42, 0, 0, 0, 0) == int(disable),
                "cannot set process THP policy")

    require(libc.prctl(42, 0, 0, 0, 0) == 0, "start with THP allowed")
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        cases = build(Path(tmp))
        try:
            for turn, name, arm, disabled in schedule():
                set_policy(disabled)
                case = cases[name]
                if arm == "native":
                    result = native(case)
                else:
                    result = benchmark.measure(name, case, arm, args.drrun, {"v15": args.client}, True,
                                               timeout=60, keep_entries=True)
                rows.append(dict(result, turn=turn, case=name, arm=arm, disabled=disabled))
        finally:
            set_policy(False)
    require("[always]" in policy.read_text().split(), "THP policy changed")
    return dict(meta=pinned, host=host, rows=rows)


def disjoint(a, b):
    """No single integer estimate is within 30% of both positive times."""
    lo, hi = sorted((a, b))
    return (7 * hi + 9) // 10 > 13 * lo // 10


def score(data):
    require(isinstance(data, dict) and data.keys() == {"meta", "host", "rows"}
            and model.fingerprint(data["meta"]) == model.fingerprint(contract()),
            "different page test registration")
    host = data["host"]
    require(isinstance(host, dict) and host.keys() == {"cpu", "processor", "kernel"}
            and uint(host["cpu"], "cpu") >= 0
            and all(isinstance(host[k], str) and host[k] for k in ("processor", "kernel")),
            "invalid page test host")
    plan = list(schedule())
    require(type(data["rows"]) is list and len(data["rows"]) == len(plan), "missing page test runs")
    groups = {name: {False: [], True: [], "work": []} for name, *_ in inputs()}
    for row, (turn, name, arm, disabled) in zip(data["rows"], plan, strict=True):
        fields = NATIVE if arm == "native" else COUNTERS
        require(isinstance(row, dict)
                and row.keys() == {"case", "turn", "disabled", "arm", "cpu_ns", "wall_ns", *fields}
                and row["case"] == name and row["arm"] == arm and row["disabled"] is disabled
                and uint(row["turn"], "turn") == turn
                and all(uint(row[k], k) > 0 for k in ("cpu_ns", "wall_ns")), "inconsistent page test row")
        if arm == "native":
            for field in fields:
                uint(row[field], field)
            require(row["cpu_ns"] == row["user_ns"] + row["system_ns"]
                    and row["user_ns"] % 1000 == row["system_ns"] % 1000 == 0, "inconsistent native CPU")
            groups[name][disabled].append(row)
        else:
            work = independent.validate_activity(row, model.NEW_SOURCE)
            groups[name]["work"].append(({k: row[k] for k in COUNTERS}, work))

    prices = model.read_model()
    details = []
    for name, group in groups.items():
        # Counter equality is a measured outcome. A fresh capture may
        # have jitter. Only identical observations support the bound.
        counters, work = zip(*group["work"], strict=True)
        equal = all(model.exact_object(w, counters[0]) for w in counters[1:])
        ns = [model.estimate_ns(w, prices) for w in work]
        readings = [[r["cpu_ns"] for r in group[disabled]] for disabled in (False, True)]
        # Timings are integer microseconds reported in ns. Avoid losing
        # the endpoint of a closed interval to floating-point rounding.
        medians = [sum(sorted(v)[TURNS // 2 - 1:TURNS // 2 + 1]) // 2 for v in readings]
        faster, slower = readings if medians[0] <= medians[1] else reversed(readings)
        details.append(dict(case=name, identical=equal, estimates_ns=ns, medians_ns=medians,
                            minor_faults=[median(r["minor_faults"] for r in group[d]) for d in (False, True)],
                            separated=equal and disjoint(*medians),
                            separated_ranges=equal and max(faster) < min(slower)
                            and disjoint(max(faster), min(slower))))
    counts = {key: sum(r[key] for r in details) for key in ("identical", "separated", "separated_ranges")}
    return dict(authority="diagnostic_only", host=host, launches=len(plan), cases=len(details),
                **counts, rows=details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--client", type=Path)
    parser.add_argument("--drrun", type=Path)
    args = parser.parse_args()
    if args.capture:
        if (args.cpu is None or args.drrun is None or args.client is None
                or args.archive is None or args.archive.exists()):
            parser.error("capture needs a CPU, drrun, a client and a new archive path")
        data = capture(args)
        result = score(data)
        revision.write(args.archive, data)
    else:
        result = score(revision.read(args.archive or ARCHIVE))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
