"""Six Dijkstra ELF/input pairs from two independent Milan boots.

Only the native wait4 receipts label the paired DAGs. Instrumented rounds
are useful for checking the rotation, but never contribute observations.
"""
from collections import defaultdict
from io import BytesIO
from pathlib import Path
import re
import tarfile
import tempfile

from . import default_model as model, order_holdout, orders
from .archive_panel import git, verified
from .working_set import registered
from collect import require


ARCHIVE = model.HERE / "relaxation-holdout.json.gz"
REFERENCE = "51e46853829eda38d2da1af7c384ecada1e3630b1859364773795daf53e1fc85"
PANEL = "dijkstra_relaxation"
ROOT = "capacity_misses/" + PANEL + "/"
REGISTRATION = "861bbe6468eb27d15730ac02359d9a3f68a78e1ac8007282b566daaf7c29d0a1"
CLOUD = "41676f9579dcfaaaeaf175c1f0c0476a7fe735909a89f80761177dc48178ffae"
MILAN = "432ed828d998117622ec885621eee243d41c6bae76abaff13505525dbebdcdae"
SOLVERS = {
    "ref": ("contest-dijkstra", "tests/contest/dijkstra/sol.cpp"),
    "heap": ("dijkstra--vecvec_getchar_pq", "experiments/judge_disagreement/variants/dijkstra/vecvec_getchar_pq.cpp"),
    "set": ("dijkstra--set_decrease_key", "experiments/judge_disagreement/variants/dijkstra/set_decrease_key.cpp"),
}


def samples(plan, phase, trials, trace, *, repetitions=7):
    result = order_holdout.samples(plan, phase, trials, repetitions=repetitions)
    # The trace distinguishes a direct native exec from a launcher with
    # the same command name. Each receipt must match a single CPU1 exec.
    events = defaultdict(list)
    for cpu, path, pid, old in re.findall(
            r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+) old_pid=(\d+)", trace):
        events[int(pid)].append((int(cpu), path, int(old)))
    seen = set()
    for trial in trials:
        if trial["arm"] == "native":
            pid = trial["pid"]
            path = "/var/tmp/durante-pr/bin/" + trial["case"]
            require(pid not in seen and events[pid] == [(1, path, pid)], "invalid native exec")
            seen.add(pid)
    return result


def journal(phase, host, reg, plan):
    raw = registered(ROOT + "evidence/" + phase + ".tar.gz", host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        trials = list(map(model.decode_report, archive.extractfile("output/trials.jsonl")))
        trace = archive.extractfile("output/exec-trace.txt").read().decode()
    order_holdout.verify_host(phase, host, reg, place, len(trials))
    require(place["cpus"] == [1], "different standalone CPU")
    return samples(plan, phase, trials, trace)


def milan():
    return model.decode_report(registered("capacity_misses/milan/frozen.json", MILAN))


def references():
    reg = model.decode_report(registered(ROOT + "registration.json", REGISTRATION))
    cloud = model.decode_report(registered(ROOT + "evidence/cloud.json", CLOUD))
    payload = reg["payload"]
    plan = model.decode_report(registered(ROOT + "frozen.json", payload["plan.json"]))
    for name, sha in plan["source_sha256"].items():
        registered(ROOT + name, sha)
    original = milan()
    groups = {p: [p + "-" + solver for solver in SOLVERS] for p in ("once", "many")}
    require(plan["protocol"]["groups"] == groups and plan["protocol"]["modes"]["native"] == []
            and original["protocol"]["groups"]["dijkstra"] == [name for name, _ in SOLVERS.values()]
            and all(cloud["primary"][k] != cloud["repeat"][k] for k in ("boot_sha256", "instance_id", "boot_disk_id"))
            and all(cloud[b]["registration_commit"] == "1c4c3018964f717c4fac8098613af29b32ce927a"
                    for b in orders.BOOTS), "different relaxation registration")
    first, second = [journal(boot, cloud[boot], reg, plan) for boot in orders.BOOTS]
    prior = order_holdout.prior_pairs()
    binaries, inputs = {b for b, _ in prior}, {s for _, s in prior}
    rows = []
    for pattern, names in groups.items():
        for name in names:
            solver = name.removeprefix(pattern + "-")
            source = original["cases"][SOLVERS[solver][0]]
            case = plan["cases"][name]
            require(case["stdin"] == "inputs/" + pattern and payload[case["stdin"]] == case["stdin_sha256"]
                    and payload["bin/" + name] == case["elf_sha256"] == source["elf_sha256"],
                    "unregistered solver or input")
            require(case["stdin_sha256"] not in inputs and case["elf_sha256"] not in binaries, "reused solver or input")
            rows.append(dict(case=PANEL + "/" + name, panel=PANEL, language="CPP20", problem="dijkstra",
                             pattern=pattern, solver=solver, source_sha256=source["source_sha256"],
                             generator_sha256=plan["source_sha256"]["inputs.py"],
                             binary_sha256=case["elf_sha256"], input_sha256=case["stdin_sha256"],
                             expected_sha256=case["expected_sha256"], gce_samples_ns=first[name],
                             peer_samples_ns=second[name]))
    require(model.fingerprint(rows) == REFERENCE, "different relaxation references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different relaxation holdout")
    fixture = registered(ROOT + "inputs.py", rows[0]["generator_sha256"])
    gen = {}
    exec(compile(fixture, ROOT + "inputs.py", "exec"), gen)
    # The two weight schedules have the same closed-form shortest distances.
    answer = gen["answer"]()
    flags = ["-std=c++20", *milan()["flags"]]
    root = model.HERE.parents[1]
    with tempfile.TemporaryDirectory() as tmp:
        binaries, cases = {}, {}
        for row in rows:
            pattern, key = row["pattern"], row["binary_sha256"]
            if pattern not in cases:
                cases[pattern] = gen["encode"](pattern)
            verified(answer, row["expected_sha256"])
            if key not in binaries:
                path = SOLVERS[row["solver"]][1]
                local = root / path
                raw = local.read_bytes() if local.is_file() else git(root, path, "HEAD")
                source = Path(tmp) / local.name
                source.write_bytes(verified(raw, row["source_sha256"]))
                binaries[key] = order_holdout.build(args, source, flags, key)
            packet = row, binaries[key], verified(cases[pattern], row["input_sha256"])
            yield (*packet, answer) if with_oracle else packet


def comparisons(rows, estimates):
    return order_holdout.comparisons(rows, estimates)
