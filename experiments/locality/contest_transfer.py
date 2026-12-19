"""Replay paired Milan observations for Scrivener query orders and Wall updates.

The original studies profiled and calibrated their solvers. Only their direct
native CPU samples supply labels here. Each new input is measured once per ELF.
"""
from collections import defaultdict
from importlib import import_module
from io import BytesIO
from itertools import groupby
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import tarfile
import tempfile

from . import benchmark, default_model as model, orders, working_set
from .archive_panel import git
from collect import require, uint


ARCHIVE = model.HERE / "contest-transfer.json.gz"
ROOT = model.HERE.parents[1]
STUDIES = ("scrivener_order", "scrivener_cache", "scrivener_pages", "scrivener_streams",
           "scrivener_lazy", "scrivener_rank", "contest_branch", "wall_locality")
SOURCES = {"scrivener": "contest_warm/scrivener.cpp", "scrivener_lifting": "contest_submissions/scrivener_lifting.cpp",
           "wall": "contest_accuracy/wall.cpp"}
COLLECTIONS = "999d0bc67104815d79977d1371a4166ef6fa657a9ea535cdf934388e76efda54"
GENERATORS = "c32e23b58d6ea73c2c1086fdddf3a8393d98360034d3279b154ca1709502487a"
REFERENCE = "525289f357203364b0a460bfc7ce6de60a97be3a117aceac1cacbed8dbb1abd7"
# scale/scrivener/interwoven_pages already occurs in independent105. Exclude
# this input even for the lifting implementation, keeping complete pairs.
EXCLUDED = "8edb596d806e8a2e62f28a04c840f9f715bdd9fc453f0caf085d5abe2ac6be9d"


def journal(study, suffix):
    name = study.replace("_", "-") if study != "contest_branch" else "wall-branch"
    return f"results/gce-{name}{suffix}/"


def native(folder, receipt, plan):
    host = receipt["platform"]
    require(host["cpu_platform"] == "AMD Milan" and host["threads_per_core"] == 1, "different Milan host")
    raw = working_set.registered(folder + "output.tar.gz", receipt["output_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as bundle:
        run = model.decode_report(bundle.extractfile("output/run.json").read())
        trace = bundle.extractfile("output/exec-trace").read().decode()
        stats = bundle.extractfile("output/trace-stats").read().decode()
    place = run["placement"]
    require(run["plan_sha256"] == receipt["freeze"]["plan_sha256"] and run["tools"] == plan["tools"]
            and place["cpu"] == plan["cpu"] == 1 and run["cgroup_allowed_cpus"] == "1"
            and place["machine"] == "x86_64" and run["cpu_steal_ticks"] == 0
            and re.findall(r"^(?:overrun|commit overrun|dropped events): (\d+)$", stats, re.M) == ["0"] * 6,
            "different plan or guest placement")
    events = defaultdict(list)
    for cpu, path, pid in re.findall(r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+)", trace):
        events[int(pid)].append((int(cpu), Path(path).name))
    cases = {c["name"]: c for c in plan["cases"]}
    samples = {(name, solver): [] for name in cases for solver in plan["binaries"]}
    for seq, trial in enumerate(run["rows"]):
        require(trial["sequence"] == seq, "reordered journal")
        if trial["arm"] != "native":
            continue
        name, solver = trial["name"], trial["program"]
        case, readings = cases[name], samples[name, solver]
        us = uint(trial["user_us"], "user") + uint(trial["sys_us"], "system")
        require(trial["rep"] == len(readings) + 1 and trial["cpu_us"] == us > 0
                and uint(trial["exit_code"], "exit") == 0 and events.pop(trial["launcher_pid"], []) == [(1, solver)]
                and trial["elf_sha256"] == plan["binaries"][solver]
                and all(trial[k] == case[k] for k in ("stdin_sha256", "stdout_sha256")), "invalid native receipt")
        readings.append(us * 1000)
    require(all(len(v) == 9 for v in samples.values()), "missing native samples")
    return place["boot_sha256"], samples


def references():
    suffixes = ("", "-repeat")
    records = {s: [model.decode_report(git(ROOT, "experiments/" + journal(s, t) + "collection.json", "HEAD"))
                   for t in suffixes] for s in STUDIES}
    require(model.fingerprint(records) == COLLECTIONS, "changed Milan registrations")
    sources = {key: benchmark.sha(git(ROOT, "experiments/" + path, "HEAD")) for key, path in SOURCES.items()}
    rows, seen = [], {EXCLUDED}
    for study, pair in records.items():
        require(pair[0]["freeze"] == pair[1]["freeze"], "different payload on repeat")
        plan = model.decode_report(working_set.registered(study + "/plan.json", pair[0]["freeze"]["plan_sha256"]))
        (boot, first), (other, second) = [native(journal(study, t), rec, plan)
                                         for t, rec in zip(suffixes, pair, strict=True)]
        require(boot != other, "reused Milan boot")
        # Keep the earliest registration of each input. Later studies reuse
        # Scrivener anchors and controls. Some Wall names denote new inputs.
        for case in plan["cases"]:
            digest = case["stdin_sha256"]
            if digest in seen:
                continue
            seen.add(digest)
            name = case["name"]
            for solver, binary in plan["binaries"].items():
                rows.append(dict(case=f"{study}/{name}/{solver}", panel=study, pattern=name, solver=solver,
                                 problem="wall" if solver == "wall" else "scrivener", source_sha256=sources[solver],
                                 binary_sha256=binary, input_sha256=digest, expected_sha256=case["stdout_sha256"],
                                 gce_samples_ns=first[name, solver], peer_samples_ns=second[name, solver]))
    require(model.fingerprint(rows) == REFERENCE, "changed contest inputs or native samples")
    return rows


def inputs(rows, args):
    """Build the three registered ELFs and generate one input at a time."""
    require(model.fingerprint(rows) == REFERENCE, "different contest registration")
    paths = ["contest_scale/variants.py", *(s + "/corpus.py" for s in STUDIES)]
    flags = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        # Copy only the registered files into a clean Python import root.
        for path in [*paths, *SOURCES.values()]:
            src = "experiments/" + path
            raw = git(ROOT, src, "HEAD") if args.sources is None else (args.sources / src).read_bytes()
            target = work / path
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(raw)
        require(model.fingerprint({p: benchmark.sha((work / p).read_bytes()) for p in paths}) == GENERATORS,
                "different contest generators")
        binaries = {}
        for solver, path in SOURCES.items():
            spec = next(r for r in rows if r["solver"] == solver)
            require(benchmark.sha((work / path).read_bytes()) == spec["source_sha256"], "different solver")
            subprocess.run(["g++", *flags, "-std=c++20", "-O2", "-static", "-s", "-march=x86-64-v2",
                            "-Wl,--build-id=none", work / path, "-o", work / solver], check=True)
            binaries[solver] = (work / solver).read_bytes()
            require(benchmark.sha(binaries[solver]) == spec["binary_sha256"], "different solver ELF")
        sys.path.insert(0, tmp)
        try:
            generators = {s: import_module(s + ".corpus").make for s in STUDIES}
        finally:
            sys.path.pop(0)
        for digest, batch in groupby(rows, key=lambda r: r["input_sha256"]):
            group = list(batch)
            spec = group[0]
            text, expected = generators[spec["panel"]](spec["pattern"])
            stdin = text.encode()
            require(benchmark.sha(stdin) == digest and all(benchmark.sha(expected.encode()) == r["expected_sha256"]
                                                           for r in group), "different contest input or oracle")
            for row in group:
                yield row, binaries[row["solver"]], stdin


def comparisons(rows, estimates):
    """One estimate must satisfy the same relative tolerance on both boots."""
    pairs = list(zip(rows, estimates, strict=True))

    def both(items):
        def matches(row, ns, pct):
            return all(100 * abs(ns - t) <= pct * t
                       for t in (median(row["gce_samples_ns"]), median(row["peer_samples_ns"])))

        return dict(n=len(items), both_within_20pct=sum(matches(r, ns, 20) for r, ns in items),
                    both_within_30pct=sum(matches(r, ns, 30) for r, ns in items))

    return dict(all=both(pairs),
                new_solver=both([(r, ns) for r, ns in pairs if r["solver"] == "scrivener_lifting"]),
                known_solvers=both([(r, ns) for r, ns in pairs if r["solver"] != "scrivener_lifting"]),
                order=orders.ordering(rows, estimates))
