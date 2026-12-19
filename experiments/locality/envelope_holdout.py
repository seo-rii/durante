"""Replay matching native Aonohako deadlines in five paired Milan studies.

Each boot used five initial reference-solver times to set whole-ms limits.
The reference solver never supplies a v15 price. Keep the other solvers,
with separate 3000 ms completions, and only the deadlines for which both
boots sent the same HTTP request. Two coin requests match at different
ratios to the initial median. Keep the ratio with each individual vote.

Use only the outer native receipts. The historical guest ran a diagnostic
shadow after each native execution. Its timing and forecasts are excluded.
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

from . import deadline_holdout as deadline, default_model as model, margin_holdout as margin
from . import orders, paired_limits as paired, revision, worker_holdout as worker
from .archive_panel import digest, verified
from .deadline_holdout import comparisons as comparisons, decisions as decisions
from collect import require, uint


ARCHIVE = model.HERE / "envelope-holdout.json.gz"
REFERENCE = "ed94d6d9af0f6c0a981e9fdd5edf56f5164a57fc9f22bf0c3dc60d95c00c4320"
PRIOR = "8add348b83ef0e9ce95b4b945ba28aecc4ba402cf8f2ad4f1efc9dd3ef9f3969"
MEMORY = "gce-v13-edit-memory"
ENVELOPE = "gce-v13-edit-envelope"
EDIT = "gce-v13-edit-distance"
COINS = "gce-v13-coin-reuse"
MIDPOINTS = "gce-v13-coin-midpoints"
# Bind the plans, protocols, original registration and infrastructure
# indexes. Each index authenticates both compressed trial journals.
PINS = {
    MEMORY: "3a2ab8b443656175f7f12711319f0dbe00beb6c611552d9b809e8ae3f72847a4",
    ENVELOPE: "5f4d112e1b3613a6043359565a7606c15948970ade6a3305ecb412b3283a3156",
    EDIT: "a0b162e226678c15da7ae78420a9a00e285d1703fab766744dd8ad2043eba953",
    COINS: "75b5d3a8ca70dda250435354e7f9c1d1f439cad7e25edba9220f878c9f4207ca",
    MIDPOINTS: "f1896b70b709094bfdc6ddeda8ba082ab6217dd5d295aae0ba26025f1cf3fdcc",
}
SOURCES = {
    **{s: worker.SOURCES[s] for s in ("antidiagonal", "full-table", "accumulator")},
    "one-row": (worker.DISTANCE, ["-DONE_ROW"]),
    "full16": (MEMORY + "/narrow_table.cpp", []),
    "amount-first": margin.SOURCES["amount-first"],
    **{"small-" + name: (worker.WIDTH, [f"-DCELL_BITS={cell}", f"-DARITH_BITS={arith}", f"-DCARRY_LEFT={carry}"])
       for name, cell, arith, carry in (("s16a32", 16, 32, 0), ("s32a32", 32, 32, 0), ("s32a64", 32, 64, 0),
                                        ("s16carry", 16, 64, 1), ("s32carry", 32, 64, 1))},
}


def prior_pairs():
    prior = worker.prior_pairs()
    rows = revision.read(worker.ARCHIVE)["reference"]
    require(model.fingerprint(rows) == worker.REFERENCE, "different worker registration")
    prior.update((r["binary_sha256"], r["input_sha256"]) for r in rows)
    require(model.fingerprint(sorted(prior)) == PRIOR, "changed earlier solver/input pairs")
    return prior


def metadata(sources, panel):
    names = ("registration.json", "evidence/infrastructure.json", "plan.json", "protocol.json")
    raw = {name: deadline.read(sources, panel + "/" + name) for name in names}
    require(model.fingerprint({k: digest(v) for k, v in raw.items()}) == PINS[panel], "different envelope registration")
    docs = {k: model.decode_report(v) for k, v in raw.items()}
    reg, plan = docs["registration.json"], docs["plan.json"]
    require(digest(raw["plan.json"]) == reg["payload"]["plan.json"] and plan["protocol"] == docs["protocol.json"]
            and plan["protocol"]["ample_ms"] == paired.AMPLE and plan["controller"] == reg["base_files"]["controller"]
            and all(reg["payload"]["bin/" + s] == sha for s, sha in plan["binaries"].items()), "changed envelope plan")
    return reg, plan, docs["evidence/infrastructure.json"]


def schedule(protocol, boot):
    """Mirror the rotation and reversal of the historical paired-reference guest."""
    groups = [(p, n) for p in protocol["problems"] for n in protocol["sizes"]]
    if boot == "repeat":
        groups.reverse()
    for stage in ("before", "alternatives", "after"):
        if stage == "alternatives":
            cells = [(p, n, s, f) for p, n in groups for s in protocol["problems"][p]["solvers"][1:]
                     for f in ("ample", *protocol["factors"])]
            if boot == "repeat":
                cells.reverse()
            for rep in range(3):
                order = cells[rep:] + cells[:rep]
                for item in order[::1 if rep % 2 == 0 else -1]:
                    yield [stage, rep, *item]
        else:
            for rep in range(5 if stage == "before" else 3):
                forward = (rep % 2 == 0) == (stage == "before")
                for p, n in groups[::1 if forward else -1]:
                    yield [stage, rep, p, n, protocol["problems"][p]["solvers"][0], "ample"]


def native_exec(lines):
    calls = [(int(cpu), Path(path).name, pid) for cpu, path, pid in re.findall(
        r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+)", "\n".join(lines))
             if Path(path).name in ("server", "Main", "drrun", "libdynamorio.so")]
    require(len(calls) == 5 and calls[0][2] != calls[2][2]
            and calls == [(1, p, calls[0][2]) for p in ("server", "Main")]
            + [(1, p, calls[2][2]) for p in ("server", "drrun", "libdynamorio.so")],
            "different native and shadow executions")


def samples(plan, boot, records, traces, *, anchors=False):
    stages = ("before", "after") if anchors else ("alternatives",)
    before = defaultdict(list)
    grouped = defaultdict(dict)
    slots = schedule(plan["protocol"], boot)
    for i, (raw, (ordinal, events), slot) in enumerate(zip(records, traces, slots, strict=True)):
        trial = model.decode_report(raw)
        require(uint(ordinal, "ordinal") == i == uint(trial["index"], "index") and trial["cell"] == slot,
                "different envelope schedule")
        native_exec(events)
        stage, rep, problem, size, solver, factor = slot
        limit = paired.AMPLE
        if factor != "ample":
            initial = before[problem, size]
            require(len(initial) == 5, "missing reference readings")
            limit = ceil(Fraction(factor) * median(initial) / 1_000_000)
        require(uint(trial["limit_ms"], "limit") == limit, "wrong integer CPU deadline")
        expected = plan["inputs"][problem][str(size)]["expected_stdout"]
        ns = paired.native(trial, expected)
        if stage == "before":
            before[problem, size].append(ns)
        if stage not in stages:
            continue
        # Five reference runs precede the alternatives and three follow.
        if stage == "after":
            rep += 5
        receipt = trial["receipt"]
        cells = grouped[problem, size, solver]
        request = trial["request_sha256"]
        cell = cells.setdefault(limit, dict(request_sha256=request, trials=[]))
        require(request == cell["request_sha256"] and rep == len(cell["trials"]), "repeated or changed request")
        cell["trials"].append(dict(boot=boot, index=i, rep=rep, factor=factor, trial_sha256=digest(raw),
                                   cpu_ns=ns, status=receipt["status"], verdict_source=receipt["verdict_source"],
                                   stdout_sha256=digest(trial["stdout"].encode())))
    return grouped


def journal(sources, panel, reg, plan, boot, host, seen, *, anchors=False):
    machine = host["platform"]
    raw = verified(deadline.read(sources, f"{panel}/evidence/{boot}.tar.gz"), host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as bundle:
        place = model.decode_report(bundle.extractfile("output/platform.json").read())
        records = bundle.extractfile("output/trials.jsonl").read().splitlines()
        traces = list(map(json.loads, bundle.extractfile("output/exec-trace.txt")))
    before, after = place["before"].split(), place["after"].split()
    require(host["exit"] == 0 and host["archive_sha256"] == reg["archive_sha256"]
            and machine["cpu_platform"] == "AMD Milan" and machine["machine_type"] == "n2d-standard-4"
            and machine["threads_per_core"] == 1 and place["phase"] == boot
            and place["boot_sha256"] == host["boot_sha256"] not in seen
            and place["cpus"] == [1] and place["cpuset"] == place["siblings"] == "1"
            and before[0] == after[0] == "cpu1" and before[8] == after[8]
            and place["plan_sha256"] == reg["payload"]["plan.json"] and len(records) == reg["expected_rows"]["."],
            "different envelope host or plan")
    seen.add(place["boot_sha256"])
    return samples(plan, boot, records, traces, anchors=anchors)


def matched(case, left, right):
    """Keep 3+3 votes at exactly the same CPU limit, independent of the factors."""
    result = []
    for ms in sorted(left.keys() & right.keys()):
        a, b = left[ms], right[ms]
        votes = a["trials"] + b["trials"]
        require(a["request_sha256"] == b["request_sha256"] and [(t["boot"], t["rep"]) for t in votes]
                == [(boot, rep) for boot in deadline.BOOTS for rep in range(3)], "different paired request")
        c = deadline.cell(case, "ample" if ms == paired.AMPLE else str(ms), ms, a["request_sha256"])
        c["trials"] = votes
        result.append(c)
    require(len(result) > 1 and result[-1]["limit_ms"] == paired.AMPLE, "missing paired deadlines or ample control")
    return result.pop(), result


def references(sources):
    prior, selected, seen, hashes = prior_pairs(), set(), set(), {}
    rows = []
    for panel in PINS:
        reg, plan, hosts = metadata(sources, panel)
        left, right = [journal(sources, panel, reg, plan, boot, hosts[boot], seen) for boot in deadline.BOOTS]
        require(left.keys() == right.keys(), "different boot cohorts")
        for key in sorted(left):
            problem, size, solver = key
            item = plan["inputs"][problem][str(size)]
            binary, stdin = plan["binaries"][solver], digest(item["stdin"].encode())
            pair = binary, stdin
            if panel == MIDPOINTS and problem == "base17-coins":
                # Identical to the sparse coin-reuse pair. Keep its first registration only.
                require(pair in selected, "changed retained coin control")
                continue
            require(pair not in prior and pair not in selected, "reused envelope solver/input")
            selected.add(pair)
            case = f"{panel}/{problem}/{size}/{solver}"
            ample, limits = matched(case, left[key], right[key])
            times = [t["cpu_ns"] for t in ample.pop("trials")]
            path = SOURCES[solver][0]
            if path not in hashes:
                hashes[path] = digest(margin.source(sources, path))
            output = item["expected_stdout"]
            oracle = digest(output.encode())
            rows.append(dict(case=case, panel=panel, problem=problem, solver=solver, language="CPP20",
                             binary_sha256=binary, source_sha256=hashes[path], input_sha256=stdin, stdin=item["stdin"],
                             oracle=output, oracle_sha256=oracle, output=output, expected_sha256=oracle,
                             ample=ample, limits=limits, gce_samples_ns=times[:3], peer_samples_ns=times[3:]))
    require(model.fingerprint(rows) == REFERENCE, "different envelope references")
    return rows


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different envelope holdout")
    opts = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for row in rows:
            key = row["binary_sha256"]
            if key not in binaries:
                path, defines = SOURCES[row["solver"]]
                src, target = Path(tmp) / Path(path).name, Path(tmp) / "Main"
                src.write_bytes(verified(margin.source(args.sources, path), row["source_sha256"]))
                subprocess.run(["g++", *opts, *orders.FLAGS, *defines, src, "-o", target], check=True)
                binaries[key] = verified(target.read_bytes(), key)
            binary = binaries[key]
            artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(binary).decode())
            spec = dict(problem=row["problem"], stdin=row["stdin"], expected_stdout=row["oracle"])
            require(all(paired.request_sha(spec, artifact, c["limit_ms"]) == c["request_sha256"]
                        for c in (row["ample"], *row["limits"])), "different envelope HTTP request")
            yield row, binary, verified(row["stdin"].encode(), row["input_sha256"])
