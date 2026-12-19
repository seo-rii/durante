"""Measure the native colors loops on fresh aligned mappings under three page policies."""
import argparse
from collections import defaultdict
from functools import cache
from itertools import product
import json
import os
from pathlib import Path
from statistics import median
from struct import pack
import subprocess
from tempfile import TemporaryDirectory

from . import benchmark, colors, default_model as model, revision, walk_measure as trial
from collect import require, uint

SOURCE = model.HERE / "page_backing.c"
COMMAND = ["cc", "-std=c17", "-Wall", "-Wextra", "-Werror", "-O2", "-static",
           "-Wl,--build-id=none", SOURCE.name, "-o", SOURCE.stem]
BINARY = "0dcc4cb4f35a43a219feeadd2415a8b7e6ed233202235ad892393edd08cf1e0f"
ARCHIVE = model.HERE / "page-backing.json.gz"
PIN = "dddec474f10a188aa51fb69688ca4a0694d156d961ab1a1b56d38c435150289b"
MODES = ("default", "nohugepage", "hugepage")
ARMS = tuple(product(colors.ORDERS, MODES))
FIELDS = ("cpu_ns", "user_ns", "system_ns", "minor", "major")


def schedule(cpu):
    """Each treatment occupies each position and precedes each other treatment once per size."""
    require(cpu in trial.CPUS, "unexpected CPU")
    sequence = []
    for turn in range(6):
        for i in range(3):
            n = colors.SIZES[(i + turn) % 3]
            for j in (0, 1, 5, 2, 4, 3):
                sequence.append((n, *ARMS[(turn + j) % 6]))
    return sequence if cpu == trial.CPUS[0] else sequence[::-1]


@cache
def histogram(n):
    counts = [0] * colors.PALETTE
    state = colors.SEED
    for _ in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        counts[state * colors.PALETTE // 2**32] += 1
    return counts


@cache
def fixture(n, layout):
    stdin, answer = colors.generate(n, layout)
    counts = histogram(n)
    words = pack("<4096I", *counts)
    pages = {i * colors.SPACING[layout] // 1024 for i, count in enumerate(counts) if count}
    return stdin, answer, words, len(pages)


def registration():
    original = colors.STUDY.plan()["samples"]
    cases = {}
    for n, layout in colors.SAMPLES:
        label = f"{n}/{layout}"
        stdin, answer, words, pages = fixture(n, layout)
        sample = dict(stdin=benchmark.sha(stdin), stdout=benchmark.sha(answer), size=len(stdin))
        require(model.exact_object(original[label], sample), "changed colors inputs or answer")
        cases[label] = dict(sample, counts=benchmark.sha(words), write_pages=pages)
    return dict(source=benchmark.sha(SOURCE.read_bytes()), command=COMMAND, binary=BINARY, cases=cases)


def build(root):
    (root / SOURCE.name).write_bytes(SOURCE.read_bytes())
    subprocess.run(COMMAND, cwd=root, check=True)
    binary = root / SOURCE.stem
    require(benchmark.sha(binary.read_bytes()) == BINARY, "different native control build")
    return binary


def measure(binary, cpu, n, layout, mode):
    stdin, answer, counts, _ = fixture(n, layout)
    result = subprocess.run([binary, mode], input=stdin, capture_output=True, timeout=5, check=True)
    header, _, payload = result.stdout.partition(b"\n")
    require(not result.stderr and payload == answer + counts, "different histogram or pair count")
    row = model.decode_report(header)
    require(row.get("cpu") == cpu, "control ran on another CPU")
    return dict(n=n, layout=layout, advice=mode, counts=benchmark.sha(counts), answer=benchmark.sha(answer), **row)


def capture():
    prior = os.sched_getaffinity(0)
    require(prior.issuperset(trial.CPUS), "both measurement CPUs must be available")
    thp = Path("/sys/kernel/mm/transparent_hugepage")
    policy = {key: (thp / key).read_text().strip() for key in ("enabled", "defrag")}
    rows = []
    with TemporaryDirectory() as tmp:
        binary = build(Path(tmp))
        plan = registration()
        try:
            for cpu in trial.CPUS:
                os.sched_setaffinity(0, {cpu})
                host = benchmark.overhead.host_identity(cpu)
                meta = dict(kernel=host["kernel"], machine=host["cpu"]["model name"], policy=policy)
                if rows:
                    require(meta == identity, "different measurement hosts")
                identity = meta
                rows.extend(measure(binary, cpu, *args) for args in schedule(cpu))
        finally:
            os.sched_setaffinity(0, prior)
    return dict(plan=plan, host=identity, rows=rows)


def score(data):
    plan = registration()
    require(set(data) == {"plan", "host", "rows"} and model.exact_object(data["plan"], plan),
            "different page control")
    host = data["host"]
    require(set(host) == {"kernel", "machine", "policy"} and set(host["policy"]) == {"enabled", "defrag"}
            and all(isinstance(v, str) and v for v in (host["kernel"], host["machine"], *host["policy"].values())),
            "invalid page control host")
    groups = defaultdict(list)
    expected = [(c, *args) for c in trial.CPUS for args in schedule(c)]
    require(len(data["rows"]) == len(expected), "incomplete page schedule")
    for row, (cpu, n, layout, mode) in zip(data["rows"], expected, strict=True):
        sample = plan["cases"][f"{n}/{layout}"]
        identity = dict(cpu=cpu, n=n, layout=layout, advice=mode, counts=sample["counts"], answer=sample["stdout"])
        require(row.keys() == identity.keys() | {"write", "read", "rss_kib", "huge_kib"}
                and model.exact_object({k: row[k] for k in identity}, identity), "wrong page schedule or answer")
        rss = uint(row["rss_kib"], "resident KiB", 16384)
        huge = uint(row["huge_kib"], "huge KiB", rss)
        require(rss % 4 == 0 and rss >= 4 * sample["write_pages"] and huge % 2048 == 0
                and (mode != "nohugepage" or huge == 0), "inconsistent page backing")
        for phase in ("write", "read"):
            values = row[phase]
            require(set(values) == set(FIELDS) and all(uint(v, k) >= 0 for k, v in values.items())
                    and values["cpu_ns"] > 0 and not (values["user_ns"] % 1000 or values["system_ns"] % 1000),
                    "invalid phase accounting")
        groups[f"cpu{cpu}/{n}/{layout}/{mode}"].append(row)

    summary = {}
    for key, rows in groups.items():
        phases = {p: {f: median(r[p][f] for r in rows) for f in FIELDS} for p in ("write", "read")}
        summary[key] = dict(repeats=len(rows), huge_kib=[r["huge_kib"] for r in rows],
                            rss_kib=median(r["rss_kib"] for r in rows),
                            total_cpu_ns=median(r["write"]["cpu_ns"] + r["read"]["cpu_ns"] for r in rows),
                            **phases)
    return dict(authority="diagnostic_only", sha256=model.fingerprint(data), launches=len(expected),
                host=host, medians=summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, help="write a fresh measurement to a new .json.gz file")
    args = parser.parse_args()
    if args.capture:
        require(not args.capture.exists(), "choose a new archive path")
        data = capture()
        report = score(data)
        revision.write(args.capture, data)
    else:
        data = revision.read(ARCHIVE)
        require(model.fingerprint(data) == PIN, "different page backing archive")
        report = score(data)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
