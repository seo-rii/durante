"""Original edit-distance judge requests with two fresh inputs on Milan.

Each cell has three native votes from each boot. Keep the independent
native request only, never the live clocks or their conditional retries.
There is no ample control here. Even the highest limit is a deadline and
none of the CPU readings are completion-time targets.
"""
import ast
from io import BytesIO
from pathlib import Path
import re
import tarfile
import tempfile

from . import deadline_holdout as deadline, default_model as model, envelope_holdout, margin_holdout as margin
from . import order_holdout, orders, shape_holdout, worker_holdout as worker
from .archive_panel import digest, verified
from collect import require, uint


PANEL = "gce-v13-edit-cutoff-cost"
PIN = "38377f807f5ea03bc1ce472409a9989301acb23dbf3334aab9edf70428675d80"
FREEZE = "40211d8b98d593944226d6e8c4928b09faf16506"
GENERATOR = "2a161fd71a43213386c6409a6b38796e5772af0502320321c60e78f6839477b8"
REFERENCE = "642dffa8b3e5850947510a038d0f2ef0f4977138592471a219b1e5fa5fd1314a"
SOURCES = {
    **{k: worker.SOURCES[k] for k in ("two-row", "full-table", "bit-vector", "computed-wrong", "immediate-wrong")},
    "full16": envelope_holdout.SOURCES["full16"],
    "checked-both": (worker.VERDICTS + "/solvers.cpp", ["-DCHECK_BOTH"]),
}
LIMITS = {"2048": [9, 15, 23, 46], "3456": [23, 37, 59, 118]}
CLOCKS = ("baseline", "adaptive")


def metadata(sources):
    require(sources is not None, "supply the pinned Aonohako sources")
    names = ("registration.json", "plan.json", "protocol.json", "evidence/infrastructure.json")
    raw = {name: deadline.read(sources, PANEL + "/" + name) for name in names}
    require(model.fingerprint({k: digest(v) for k, v in raw.items()}) == PIN, "different cutoff registration")
    reg, plan, protocol, hosts = map(model.decode_report, raw.values())
    p = plan["protocol"]
    require(reg["payload"]["plan.json"] == digest(raw["plan.json"])
            and reg["base_files"]["controller"] == plan["controller"]
            and all(p[k] == v for k, v in protocol.items()) and p["repetitions"] == 3
            and (p["nominal_wall_ms"], p["nominal_memory_mb"], p["output_bytes"]) == (60000, 768, 8 << 20)
            and set(plan["inputs"]) == set(LIMITS) and set(p["solvers"]) == set(plan["binaries"]) == set(SOURCES)
            and all(reg["payload"]["bin/" + k] == v for k, v in plan["binaries"].items())
            and reg["expected_rows"]["."] == 168 and set(hosts) == set(deadline.BOOTS), "different cutoff plan")
    for name in ("guest.py", "cutoff.py", "panel.py"):
        folder = worker.EDIT if name == "panel.py" else PANEL
        verified(deadline.read(sources, folder + "/" + name), reg["payload"][name])
    return reg, plan, hosts


def fixtures(sources, plan):
    # Extract just the generator and Python Levenshtein oracle. The original
    # packaging script also has a compiler and a solver runner.
    path = "gce-v13-edit-distance/prepare.py"
    tree = ast.parse(verified(deadline.read(sources, path), GENERATOR), filename=path)
    tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name in ("text", "bit_distance")]
    pure = {}
    exec(compile(tree, path, "exec"), pure)
    for n, m, left, right, alphabet in plan["protocol"]["inputs"]:
        a, b = pure["text"](n, left, alphabet), pure["text"](m, right, alphabet)
        name = str(n)
        item = plan["inputs"][name]
        require(item["stdin"] == f"{a}\n{b}\n" and item["expected_stdout"] == f"{pure['bit_distance'](a, b)}\n"
                and item["limits_ms"] == LIMITS[name], "different cutoff input, oracle or limits")
        yield name, item


def schedule(plan, boot):
    cells = [(size, solver, ms) for size, item in plan["inputs"].items()
             for solver in plan["protocol"]["solvers"] for ms in item["limits_ms"]]
    if boot == "repeat":
        cells.reverse()
    for rep in range(plan["protocol"]["repetitions"]):
        offset = rep % len(cells)
        for size, solver, ms in cells[offset:] + cells[:offset]:
            yield [rep, size, solver, ms]


def process(lines, clock):
    calls = []
    for line in lines:
        hit = re.search(r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+)", line)
        require(hit, "malformed cutoff trace")
        cpu, path, pid = hit.groups()
        name = Path(path).name
        if name in ("server", "Main", "drrun", "libdynamorio.so"):
            if name in ("server", "drrun"):
                expected = "/opt/durante/server" if name == "server" else "/opt/durante/dynamorio/bin64/drrun"
                require(path == expected, "different cutoff launcher")
            calls.append((int(cpu), name, int(pid)))
    names = ("server", "drrun", "libdynamorio.so") if clock else ("server", "Main")
    require(calls and calls[0][2] > 0 and calls == [(1, name, calls[0][2]) for name in names],
            "different cutoff execution")
    return calls[0][2]


def journal(sources, reg, plan, boot, host, seen):
    platform = host["platform"]
    raw = verified(deadline.read(sources, f"{PANEL}/evidence/{boot}.tar.gz"), host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        records = archive.extractfile("output/trials.jsonl").read().splitlines()
        traces = map(model.decode_report, archive.extractfile("output/exec-trace.txt").read().splitlines())
    before, after = place["before"].split(), place["after"].split()
    require(host["registration_commit"] == FREEZE and uint(host["exit"], "exit") == 0
            and host["archive_sha256"] == reg["archive_sha256"]
            and host["base_archive_sha256"] == reg["base_archive_sha256"]
            and platform["cpu_platform"] == "AMD Milan" and platform["machine_type"] == "n2d-standard-4"
            and uint(platform["threads_per_core"], "threads") == 1 and place["phase"] == boot
            and place["boot_sha256"] == host["boot_sha256"] not in seen
            and place["cpus"] == [1] and place["cpuset"] == place["siblings"] == "1"
            and before[0] == after[0] == "cpu1" and before[8] == after[8]
            and place["plan_sha256"] == reg["payload"]["plan.json"] and len(records) == reg["expected_rows"]["."],
            "different cutoff host, plan or trial count")
    seen.add(place["boot_sha256"])
    for index, (raw, cell) in enumerate(zip(records, schedule(plan, boot), strict=True)):
        group = model.decode_report(raw)
        routes, requests = group["routes"], group["requests"]
        require(uint(group["index"], "index") == index and group["cell"] == cell
                and uint(group["cell"][0], "rep") == cell[0] and uint(group["cell"][3], "limit") == cell[3]
                and set(routes) == set(CLOCKS), "different cutoff schedule")
        arms = ["native", *CLOCKS]
        if (cell[0] + (boot == "repeat")) % 2:
            arms.reverse()
        offset = index % len(arms)
        arms = arms[offset:] + arms[:offset]
        retries = [arm + "_fallback" for arm in arms if routes.get(arm) == "fallback"]
        require(list(requests) == arms + retries, "different cutoff request order")
        processes = set()
        for arm in requests:
            trace = next(traces, None)
            require(trace is not None and uint(trace[0], "trace index") == index and trace[1] == arm,
                    "different cutoff trace order")
            pid = process(trace[2], arm in CLOCKS)
            require(pid not in processes, "reused cutoff process")
            processes.add(pid)
        yield index, cell, requests["native"]
    require(next(traces, None) is None, "unexpected cutoff trace")


def attach(sources, reg, plan, hosts, cells):
    seen = set()
    for boot in deadline.BOOTS:
        for i, (rep, name, solver, ms), request in journal(sources, reg, plan, boot, hosts[boot], seen):
            row, c = cells[name, solver, ms]
            sha = request["request_sha256"]
            if not c["trials"]:
                c["request_sha256"] = sha
            require(sha == c["request_sha256"], "changed native cutoff request")
            vote = deadline.receipt(request["receipt"], request["stdout"], row, ms, ample=False)
            c["trials"].append(dict(vote, boot=boot, rep=rep, index=i, native_sha256=model.fingerprint(request)))
    require(len({c["request_sha256"] for _, c in cells.values()}) == len(cells) and
            all([(t["boot"], t["rep"]) for t in c["trials"]] == [(b, r) for b in deadline.BOOTS for r in range(3)]
                for _, c in cells.values()), "missing or repeated cutoff request")


def references(sources=None):
    reg, plan, hosts = metadata(sources)
    prior = shape_holdout.enrolled_pairs(sources)
    binaries, inputs = map(set, zip(*prior))
    require({s for s, sha in plan["binaries"].items() if sha not in binaries} == {"checked-both"},
            "different cutoff solver overlap")
    hashes = {path: digest(deadline.read(sources, path)) for path in {x[0] for x in SOURCES.values()}}
    rows, cells = [], {}
    for name, item in fixtures(sources, plan):
        key = digest(item["stdin"].encode())
        require(key not in inputs, "reused cutoff input")
        inputs.add(key)
        oracle = item["expected_stdout"]
        for solver in plan["protocol"]["solvers"]:
            case = f"{PANEL}/{name}/{solver}"
            output = {"computed-wrong": f"{int(oracle) + 1}\n", "immediate-wrong": "-1\n"}.get(solver, oracle)
            limits = [deadline.cell(case, str(ms), ms, None) for ms in item["limits_ms"]]
            row = dict(case=case, panel=PANEL, problem="edit-live", solver=solver, language="CPP20",
                       binary_sha256=plan["binaries"][solver], source_sha256=hashes[SOURCES[solver][0]],
                       input_sha256=key, stdin=item["stdin"], oracle=oracle, oracle_sha256=digest(oracle.encode()),
                       output=output, expected_sha256=digest(output.encode()), limits=limits)
            rows.append(row)
            for c in limits:
                cells[name, solver, c["limit_ms"]] = row, c
    require(len(rows) == 14 and len(cells) == 56, "different cutoff grid")
    attach(sources, reg, plan, hosts, cells)
    require(model.fingerprint(rows) == REFERENCE, "different cutoff references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different cutoff holdout")
    require(args.sources is not None, "supply the pinned Aonohako sources")
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for row in rows:
            key = row["binary_sha256"]
            if key not in binaries:
                path, defines = SOURCES[row["solver"]]
                src = Path(tmp) / Path(path).name
                src.write_bytes(verified(deadline.read(args.sources, path), row["source_sha256"]))
                binaries[key] = order_holdout.build(args, src, [*orders.FLAGS, *defines], key)
            elf = binaries[key]
            require(all(margin.request_sha(row, elf, c["limit_ms"]) == c["request_sha256"] for c in row["limits"]),
                    "different cutoff HTTP request")
            packet = row, elf, verified(row["stdin"].encode(), row["input_sha256"])
            oracle = verified(row["oracle"].encode(), row["oracle_sha256"])
            yield (*packet, oracle) if with_oracle else packet
