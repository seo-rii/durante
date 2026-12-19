"""Replay the native CPU decisions of three historical Milan studies.

Paths-margin retested 25 and 39 ms with adjacent millisecond limits on two
graphs from paths-live. Its third graph used the previous per-vertex factors
plus neighbors of two interpolated native medians. Paths-size39 used three
graph sizes at 39 ms and a 40 ms control chosen after earlier block8 errors.
Coin-live scaled a previous coin-first CPU per target by four fixed factors.
These are fresh v15 solver/input pairs. The historical margins were selected.

Each boot supplies three native votes per limit and three separate ample
completions. Exclude the clock arm, conditional fallback and retained controls.
Keep split votes in the trial counts and report unanimity separately.
"""
import base64
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from . import contest_holdout, deadline_holdout as deadline, default_model as model, named_inputs, native_holdout
from . import revision
from .archive_panel import digest, git, verified
from .deadline_holdout import comparisons as comparisons, decisions as decisions
from collect import require, uint


ARCHIVE = model.HERE / "margin-holdout.json.gz"
REFERENCE = "25221e8e6a4115545f067cd76dcf79935375e7ec8afcddcfc6661de6daba2919"
PRIOR = "c2e5aba67d24adffa32b4ceacc77a3ea5f8aa27ca706e66dac62a8cc51d592fa"
MARGIN = "gce-v13-paths-margin"
SIZE = "gce-v13-paths-size39"
COIN = "gce-v13-coin-live"
# Each fingerprint binds the registration, protocol, plan or cases, and the
# original infrastructure index with the two compressed receipt digests.
PINS = {
    MARGIN: "e3c7cf85d83b03e88f0ca9909f2a9cea914332d15f3566d1c23209b15ab4b3f7",
    SIZE: "d4606314793f13b808cfe509b3639bcab9758993cad0c7e87c707a98ce858892",
    COIN: "807c29955e0d16b43231a5d73b18635ef9f81da6a2a25a2543ecdb3ca3324464",
}
GRAPH = "gce-v13-paths-holdouts/"
HEADERS = {deadline.PILOT + "generator.hpp": deadline.HEADERS[deadline.PILOT + "generator.hpp"],
           GRAPH + "graph.hpp": "b547a6bf79535d9bc8db6d204aea0131745b17d9f02d6f01ddd989f6033ea19f"}
VARIANTS = deadline.PATHS + "/variants.cpp"
COIN_SOURCE = "capacity_misses/coin_scale/coin.cpp"
SOURCES = {
    "block8": (VARIANTS, ["-DBLOCK_SIZE=8"]),
    "block2048": (VARIANTS, ["-DBLOCK_SIZE=2048"]),
    "ordered_set": (VARIANTS, ["-DORDERED_SET"]),
    "radix": ("gce-v13-paths-live/radix.cpp", []),
    "indexed_heap": (GRAPH + "indexed_heap.cpp", []),
    "hop_count": (SIZE + "/hop_count.cpp", []),
    "coin-first": (COIN_SOURCE, ["-DCOIN_FIRST"]),
    "amount-first": (COIN_SOURCE, []),
    "accumulator": ("capacity_misses/coin_inner_store/accumulator.cpp", []),
    "frontier": (COIN + "/frontier.cpp", []),
}


def source(sources, name):
    if name.startswith("capacity_misses/"):
        return git(model.HERE.parents[1], "experiments/" + name, "HEAD")
    return deadline.read(sources, name)


def prior_pairs():
    seen = native_holdout.prior_pairs()
    for study in (native_holdout, named_inputs, contest_holdout, deadline):
        rows = revision.read(study.ARCHIVE)["reference"]
        require(model.fingerprint(rows) == study.REFERENCE, "changed earlier holdout")
        seen.update((r["binary_sha256"], r["input_sha256"]) for r in rows)
    require(model.fingerprint(sorted(seen)) == PRIOR, "different earlier solver/input pairs")
    return seen


def metadata(sources, panel):
    names = ("registration.json", "evidence/infrastructure.json", "protocol.json",
             "cases.json" if panel == SIZE else "plan.json")
    blobs = {name: deadline.read(sources, panel + "/" + name) for name in names}
    require(model.fingerprint({k: digest(v) for k, v in blobs.items()}) == PINS[panel],
            "different margin registration")
    docs = {k: model.decode_report(v) for k, v in blobs.items()}
    if panel != SIZE:
        plan, reg = docs["plan.json"], docs["registration.json"]
        require(plan["protocol"] == docs["protocol.json"] and digest(blobs["plan.json"]) == reg["payload"]["plan.json"]
                and plan["controller"] == reg["base_files"]["controller"], "different live study plan")
    return docs


def cases(panel, docs):
    reg, proto = docs["registration.json"], docs["protocol.json"]
    if panel == SIZE:
        for name in proto["sizes"]:
            item = docs["cases.json"][name]
            verified(item["stdin"].encode(), item["input_sha256"])
            verified(item["expected_stdout"].encode(), item["stdout_sha256"])
            for solver in proto["submissions"]:
                requests = {}
                for identity, sha in reg["request_sha256"].items():
                    key, role, ms, mode = json.loads(identity)
                    if (key, role) == (name, solver):
                        require(mode in ("correct", "off-limit") and ms not in requests, "duplicate size control")
                        requests[ms] = sha
                yield name, solver, item, requests, proto["limits_ms"]["ample"]
    else:
        plan = docs["plan.json"]
        for name, item in plan["inputs"].items():
            for solver in proto["solvers"]:
                require(plan["binaries"][solver] == reg["payload"]["bin/" + solver], "different live solver")
                # The live registrations bind the requests via the native
                # journals. Rebuild their exact HTTP bodies before capture.
                yield name, solver, item, dict.fromkeys(item["limits_ms"]), proto["ample_ms"]


def schedule(plan, boot):
    """The live guest reversed the second boot, then rotated by one cell per round."""
    cells = [(key, solver, ms) for key, item in plan["inputs"].items()
             for solver in plan["protocol"]["solvers"] for ms in item["limits_ms"]]
    if boot == "repeat":
        cells.reverse()
    for rep in range(3):
        for item in cells[rep:] + cells[:rep]:
            yield [rep, *item]


def native_exec(lines):
    calls = [(int(cpu), Path(path).name, pid) for cpu, path, pid in re.findall(
        r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+)", "\n".join(lines))
             if Path(path).name in ("server", "Main", "drrun", "libdynamorio.so")]
    require(len(calls) == 2 and calls == [(1, "server", calls[0][2]), (1, "Main", calls[0][2])],
            "different native execution")


def journal(sources, panel, docs, boot, seen):
    reg = docs["registration.json"]
    host = docs["evidence/infrastructure.json"][boot]
    machine = host["platform"]
    raw = verified(deadline.read(sources, f"{panel}/evidence/{boot}.tar.gz"), host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        records = archive.extractfile("output/trials.jsonl").read().splitlines()
        traces = list(map(json.loads, archive.extractfile("output/exec-trace.txt")))
    before, after = place["before"].split(), place["after"].split()
    require(host["exit"] == 0 and host["archive_sha256"] == reg["archive_sha256"]
            and machine["cpu_platform"] == "AMD Milan" and machine["machine_type"] == "n2d-standard-4"
            and machine["threads_per_core"] == 1 and place["phase"] == boot
            and place["boot_sha256"] == host["boot_sha256"] not in seen
            and place["affinity" if panel == SIZE else "cpus"] == [1] and place["cpuset"] == place["siblings"] == "1"
            and before[0] == after[0] == "cpu1" and before[8] == after[8]
            and place["plan_sha256"] == reg["payload"]["plan.json"] and len(records) == reg["expected_rows"]["."],
            "different margin host or plan")
    seen.add(place["boot_sha256"])
    if panel == SIZE:
        require(place["controller_sha256"] == reg["payload"]["controller"], "different size controller")
        for i, (line, (ordinal, events)) in enumerate(zip(records, traces, strict=True)):
            trial = model.decode_report(line)
            require(uint(ordinal, "ordinal") == i == uint(trial["index"], "index"), "different size order")
            name, solver, ms, _ = trial["cell"]
            if trial["arm"] != "native" or name not in docs["protocol.json"]["sizes"]:
                continue
            require(trial["endpoint"] == "native", "different size endpoint")
            native_exec(events)
            yield i, [trial["rep"], name, solver, ms], trial["result"], trial
    else:
        native = ((idx, events) for idx, kind, events in traces if kind == "native")
        for i, (line, (ordinal, events), cell) in enumerate(zip(records, native, schedule(docs["plan.json"], boot),
                                                                strict=True)):
            trial = model.decode_report(line)
            require(uint(ordinal, "ordinal") == i == uint(trial["index"], "index") and trial["cell"] == cell,
                    "different live schedule")
            native_exec(events)
            request = trial["requests"]["native"]
            yield i, cell, request["receipt"], request


def attach(sources, panel, docs, selected, boots):
    for boot in deadline.BOOTS:
        for i, (rep, name, solver, ms), response, request in journal(sources, panel, docs, boot, boots):
            row, limits = selected[name, solver]
            c = limits[ms]
            if c["request_sha256"] is None:
                c["request_sha256"] = request["request_sha256"]
            require(request["request_sha256"] == c["request_sha256"], "changed native request")
            outcome = deadline.receipt(response, request["stdout"], row, ms, c["boundary"] == "ample")
            c["trials"].append(dict(outcome, boot=boot, index=i, rep=uint(rep, "rep"),
                                    native_sha256=model.fingerprint(request)))
    for row, limits in selected.values():
        for c in limits.values():
            require([(t["boot"], t["rep"]) for t in c["trials"]]
                    == [(b, r) for b in deadline.BOOTS for r in range(3)], "missing native repetition")
        ample = [t["cpu_ns"] for t in row["ample"].pop("trials")]
        row.update(gce_samples_ns=ample[:3], peer_samples_ns=ample[3:])


def references(sources):
    require(sources is not None, "supply --sources with the Aonohako tree")
    prior, rows, boots, hashes = prior_pairs(), [], set(), {}
    for path, sha in HEADERS.items():
        verified(source(sources, path), sha)
    for panel in PINS:
        docs = metadata(sources, panel)
        selected = {}
        for name, solver, item, requests, ample in cases(panel, docs):
            case = f"{panel}/{name}/{solver}"
            src = SOURCES[solver][0]
            if src not in hashes:
                hashes[src] = digest(source(sources, src))
            key = digest(item["stdin"].encode())
            binary = docs["registration.json"]["payload"]["bin/" + solver]
            require((binary, key) not in prior and ample in requests and len(requests) > 1,
                    "reused solver/input or missing ample control")
            prior.add((binary, key))
            oracle = item["expected_stdout"]
            output = item["incorrect_stdout"] if solver == "hop_count" else oracle
            limits = {ms: deadline.cell(case, "ample" if ms == ample else str(ms), ms, req)
                      for ms, req in requests.items()}
            problem = "shortest-paths-pilot" if panel == SIZE else docs["protocol.json"]["problem_id"]
            row = dict(case=case, panel=panel, problem=problem, solver=solver, language="CPP20",
                       binary_sha256=binary, source_sha256=hashes[src], input_sha256=key, stdin=item["stdin"],
                       oracle=oracle, oracle_sha256=digest(oracle.encode()), output=output,
                       expected_sha256=digest(output.encode()), ample=limits[ample],
                       limits=[limits[ms] for ms in sorted(limits) if ms != ample])
            selected[name, solver] = row, limits
            rows.append(row)
        attach(sources, panel, docs, selected, boots)
    require(model.fingerprint(rows) == REFERENCE, "changed margin references")
    return rows


def request_sha(row, binary, ms):
    artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(binary).decode())
    request = dict(problem_id=row["problem"], lang="CPP20", binaries=[artifact], stdin=row["stdin"],
                   expected_stdout=row["oracle"], emit_logs=True,
                   limits=dict(time_ms=ms, wall_time_ms=60000, memory_mb=768, output_bytes=8 << 20))
    return digest(json.dumps(request).encode())


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different margin holdout")
    opts = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def copy(name, sha):
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(verified(source(args.sources, name), sha))
            return dest

        for name, sha in HEADERS.items():
            copy(name, sha)
        binaries = {}
        for row in rows:
            key, solver = row["binary_sha256"], row["solver"]
            if key not in binaries:
                name, defines = SOURCES[solver]
                src, target = copy(name, row["source_sha256"]), root / "Main"
                arch = [] if row["panel"] == COIN or solver == "hop_count" else ["-march=x86-64-v2"]
                subprocess.run(["g++", *opts, "-std=c++20", "-O2", "-static", "-s", *arch, "-Wl,--build-id=none",
                                *defines, src, "-o", target], check=True)
                binaries[key] = verified(target.read_bytes(), key)
            elf = binaries[key]
            require(all(request_sha(row, elf, c["limit_ms"]) == c["request_sha256"]
                        for c in (row["ample"], *row["limits"])), "different margin HTTP request")
            verified(row["oracle"].encode(), row["oracle_sha256"])
            verified(row["output"].encode(), row["expected_sha256"])
            yield row, elf, verified(row["stdin"].encode(), row["input_sha256"])
