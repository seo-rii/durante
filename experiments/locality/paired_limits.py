"""Replay native CPU deadlines from two Milan boots of the v13 shadow study.

Use the outer native response only. The old shadow estimates and the native
reference solver's speed never enter the ordinary v15 prediction. The latter
is needed only to verify the actual deadlines submitted to Aonohako.
"""
import base64
from collections import defaultdict
from fractions import Fraction
from io import BytesIO
import json
from math import ceil
from pathlib import Path
import re
from statistics import median
import subprocess
import tarfile
import tempfile

from . import benchmark, default_model as model, observations, orders, peer, revision
from .archive_panel import git, verified
from collect import require, uint

ARCHIVE = model.HERE / "paired-limits.json.gz"
ROOT = model.HERE.parents[1]
AONOHAKO = "ae1322612ad40fa664bdf4edc35f8c041a68d5e7"
FOLDER = "docs/durante/gce-v13-paired-reference/"
REGISTRATION = "789799a5f3a40d4563be33939928c1c95073528d6800fc0c47c0a95e8449508b"
HOSTS = "4387b2c001bdebf91d60820beacbd523890e0fbb7ab5c21c28b148dc887f2d4e"
REFERENCE = "189715d2c1ab7d95bc9bc1812a1cf00263554d46eca19be95fe46273f9ea9161"
SOURCES = {"maxsub-floor": "maxsub.cpp", "path-mwis": "mwis.cpp"}
AMPLE = 3000


def source(problem):
    path = "experiments/capacity_misses/" + problem.replace("-", "_") + "/" + SOURCES[problem]
    return git(ROOT, path, "HEAD")


def native(trial, expected):
    response = trial["receipt"]
    source, ns, peak = observations.cpu_sample(response)
    shadow = response["work_measurement_shadow"]
    require(source == "wait_rusage" and not response.get("stdout_truncated")
            and not response.get("stderr_truncated") and shadow["authority"] == "diagnostic_only"
            and shadow["primary_status"] == response["status"]
            and shadow["primary_cpu_time_ms"] == response["cpu_time_ms"], "different primary receipt")
    limit = trial["limit_ms"] * 1_000_000
    reason = response["verdict_source"]
    if response["status"] == "Accepted":
        require(reason == "stdout" and uint(response["exit_code"], "exit") == 0
                and trial["stdout"] == expected and ns <= limit, "invalid native completion")
    else:
        require(response["status"] == "Time Limit Exceeded" and limit < ns and trial["limit_ms"] != AMPLE
                and reason == ("cpu_time" if peak > limit else "cpu_time_final"), "invalid native timeout")
    return ns


def boot(raw, phase, host, registration, plan):
    platform = host["platform"]
    require(host["exit"] == 0 and host["archive_sha256"] == registration["archive_sha256"]
            and platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1,
            "different Milan host")
    with tarfile.open(fileobj=BytesIO(verified(raw, host["raw_sha256"])), mode="r:gz") as bundle:
        placement = json.load(bundle.extractfile("output/platform.json"))
        trials = list(map(model.decode_report, bundle.extractfile("output/trials.jsonl")))
        traces = list(map(json.loads, bundle.extractfile("output/exec-trace.txt")))
    require(placement["phase"] == phase and placement["boot_sha256"] == host["boot_sha256"]
            and placement["plan_sha256"] == registration["payload"]["plan.json"]
            and placement["cpus"] == [1] and placement["cpuset"] == placement["siblings"] == "1"
            and len(trials) == registration["expected_rows"]["."] == 92, "different plan or placement")
    protocol = plan["protocol"]
    groups = defaultdict(list)
    for index, (r, (ordinal, events)) in enumerate(zip(trials, traces, strict=True)):
        # One native Main, followed by a separate instrumented replay.
        execs = [(int(cpu), Path(path).name) for cpu, path in re.findall(
            r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=", "\n".join(events))
                 if Path(path).name in ("server", "Main", "drrun", "libdynamorio.so")]
        require(index == ordinal == r["index"] and execs == [(1, "server"), (1, "Main"), (1, "server"),
                                                             (1, "drrun"), (1, "libdynamorio.so")],
                "different native and shadow placement")
        stage, rep, problem, size, solver, factor = r["cell"]
        reference = protocol["problems"][problem]["solvers"][0]
        group = groups[problem, size, solver, stage, factor]
        limit = AMPLE
        if factor != "ample":
            before = groups[problem, size, reference, "before", "ample"]
            require(len(before) == 3 and factor in protocol["factors"], "missing initial references")
            limit = ceil(Fraction(factor) * median(t["cpu_ns"] for t in before) / 1_000_000)
        require(rep == len(group) and r["limit_ms"] == limit, "wrong repetition or deadline")
        ns = native(r, plan["inputs"][problem][str(size)]["expected_stdout"])
        group.append(dict(boot=phase, index=index, request_sha256=r["request_sha256"], limit_ms=limit,
                          cpu_ns=ns, timeout=r["receipt"]["status"] == "Time Limit Exceeded"))
    return groups


def references(sources):
    require(sources is not None, "supply --sources with the Aonohako repository")

    def read(path):
        return git(sources, FOLDER + path, AONOHAKO)

    reg = model.decode_report(verified(read("registration.json"), REGISTRATION))
    plan = model.decode_report(verified(read("plan.json"), reg["payload"]["plan.json"]))
    hosts = model.decode_report(verified(read("evidence/infrastructure.json"), HOSTS))
    require(hosts["primary"]["boot_sha256"] != hosts["repeat"]["boot_sha256"], "repeated Milan boot")
    boots = [boot(read("evidence/" + phase + ".tar.gz"), phase, hosts[phase], reg, plan)
             for phase in orders.BOOTS]
    prior = revision.read(orders.ARCHIVE)["reference"]
    require(model.fingerprint(prior) == orders.REFERENCE, "different order inputs")
    used = {(r["binary_sha256"], r["input_sha256"]) for r in prior}
    rows = []
    for problem, spec in plan["protocol"]["problems"].items():
        src = benchmark.sha(source(problem))
        for size, data in plan["inputs"][problem].items():
            input_sha = benchmark.sha(data["stdin"].encode())
            for solver in spec["solvers"]:
                binary = plan["binaries"][solver]
                require(binary == reg["payload"]["bin/" + solver], "changed solver")
                # path-mwis at 2^21 already appeared in the implementation-order panel.
                if (binary, input_sha) in used:
                    continue
                ample, limits, requests = [], defaultdict(list), {}
                for groups in boots:
                    def samples(stage, factor, count):
                        trials = groups[problem, int(size), solver, stage, factor]
                        require(len(trials) == count, "missing native samples")
                        for t in trials:
                            ms, digest = t["limit_ms"], t["request_sha256"]
                            require(requests.setdefault(ms, digest) == digest, "changed request")
                        return trials

                    if solver == spec["solvers"][0]:
                        controls = samples("before", "ample", 3) + samples("after", "ample", 2)
                    else:
                        controls = samples("alternatives", "ample", 3)
                        for factor in plan["protocol"]["factors"]:
                            for t in samples("alternatives", factor, 3):
                                limits[t["limit_ms"]].append({k: t[k] for k in ("boot", "index", "cpu_ns", "timeout")})
                    ample.append([t["cpu_ns"] for t in controls])
                rows.append(dict(case=f"paired/{problem}/{size}/{solver}", problem=problem, solver=solver,
                                 language="CPP20", source_sha256=src, binary_sha256=binary,
                                 input_sha256=input_sha, expected_sha256=benchmark.sha(data["expected_stdout"].encode()),
                                 **data, gce_samples_ns=ample[0], peer_samples_ns=ample[1],
                                 ample_request_sha256=requests[AMPLE],
                                 limits=[dict(limit_ms=ms, request_sha256=requests[ms], trials=trials)
                                         for ms, trials in sorted(limits.items())]))
    require(model.fingerprint(rows) == REFERENCE, "different paired native references")
    return rows


def request_sha(row, artifact, limit):
    # Preserve the historical field order and JSON whitespace.
    payload = dict(problem_id="registered-" + row["problem"], lang="CPP20", binaries=[artifact],
                   stdin=row["stdin"], expected_stdout=row["expected_stdout"], emit_logs=True,
                   limits=dict(time_ms=limit, wall_time_ms=60000, memory_mb=768, output_bytes=8 << 20),
                   work_measurement_shadow=True,
                   work_measurement_limits=dict(cpu_time_ms=120000, wall_time_ms=170000, memory_mb=1024))
    return benchmark.sha(json.dumps(payload).encode())


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different paired inputs")
    flags = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for row in rows:
            problem, solver = row["problem"], row["solver"]
            if solver not in binaries:
                path, target = Path(tmp) / SOURCES[problem], Path(tmp) / solver
                path.write_bytes(verified(source(problem), row["source_sha256"]))
                subprocess.run(["g++", *flags, *orders.FLAGS, "-DSOLVER_" + solver.upper(), path, "-o", target],
                               check=True)
                binaries[solver] = target.read_bytes()
            binary = verified(binaries[solver], row["binary_sha256"])
            artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(binary).decode())
            require(request_sha(row, artifact, AMPLE) == row["ample_request_sha256"]
                    and all(request_sha(row, artifact, c["limit_ms"]) == c["request_sha256"]
                            for c in row["limits"]), "different registered HTTP request")
            verified(row["expected_stdout"].encode(), row["expected_sha256"])
            yield row, binary, verified(row["stdin"].encode(), row["input_sha256"])


def comparisons(rows, estimates):
    """One vote per ELF, input and exact limit. Exclude split votes only after merging both boots."""
    trials, unanimous = [], []
    split = 0
    for row, ns in zip(rows, estimates, strict=True):
        for cell in row["limits"]:
            over = ns > cell["limit_ms"] * 1_000_000
            votes = [t["timeout"] for t in cell["trials"]]
            trials.extend((vote, over) for vote in votes)
            if len(set(votes)) == 1:
                unanimous.append((votes[0], over))
            else:
                split += 1
    counts = model.verdict_errors(unanimous)
    counts.update(split=split, correct=counts["n"] - counts["false_pass"] - counts["false_timeout"])
    repeat = [dict(row, gce_samples_ns=row["peer_samples_ns"]) for row in rows]
    return dict(trials=model.verdict_errors(trials), distinct_cpu_limits=counts, repeat=peer.compare(repeat, estimates))
