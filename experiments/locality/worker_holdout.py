"""Additional Aonohako judge decisions from paired Milan boots.

Connectivity used 64 ms after exploring 32/64 ms. Its 4000 ms diagnostic
requests include a separate *native* arm. The successor pointer submission
has a 1000 ms native control in addition to its 96 ms deadline. Keep only
previously unused executable/input pairs and the ordinary, correct oracle.

Edit and coin trials used a grid based on earlier native timings. Reserve
the largest of four limits for CPU labels only. Include implementations
whose six runs there completed with at least 2x headroom on both inputs.
This screens out the slower kernels and is not a representative sample.
Skip the retained 17 ms coin control, clock arms and fallback requests.
"""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

from . import alternative_holdout, deadline_holdout as deadline, default_model as model, margin_holdout as margin, revision
from .archive_panel import digest, verified
from .deadline_holdout import comparisons as comparisons, decisions as decisions
from collect import require, uint

ARCHIVE = model.HERE / "worker-holdout.json.gz"
REFERENCE = "adc1162ec8ef78a3d4f2222586a9de5438039cc24f62f882c1ceaba4bd6a8a3b"
PRIOR = "b1ad7e4b9c56d84dbf2e3e444420c13a0cef07e9be93349b2fd07431a33bb520"
DC = "gce-v13-connectivity-64ms"
SUCCESSOR = "gce-v13-completed-successor"
EDIT = "gce-v13-edit-live"
VERDICTS = "gce-v13-edit-live-verdicts"
CALLER = "gce-v13-coin-caller"
EARLY = "gce-v13-coin-early"
PINS = {
    DC: "932bc8661c4d78d3023eb6069cb3e573cd3961b175c386b523028486bd1d9e7c",
    SUCCESSOR: "31fedfcc6eb891dab9ee586a622896eda3e88933dac08371a2a8114ec6abd778",
    EDIT: "556367017558000fff65fbaccb7501a879a6d5e4e162a00d22d30e1302b51429",
    VERDICTS: "e61bdb1f272c88f3312ce71f2d46127e0280c155c92ff8bb0c3fe39628c7d148",
    CALLER: "fba759e3eb3d033e411f73c10c72f11901b136822d977050e360ca811c604cd6",
    EARLY: "a5eb789d0132f5dba963c6c3769e8554cb6c8e42b14ff0a1f546663ce3fa39c8",
}
GRAPH = "gce-v13-dynamic-connectivity"
POINTER = "gce-v13-functional-successor"
HEADERS = {
    GRAPH + "/solvers/common.hpp": "d3faf9c5cc36ed687f2a0262bbe615fdea21831c9c71ae946b6f44ee201de061",
    POINTER + "/solvers/common.hpp": "4c50af359644bfcb10fa010737a87048ee5082f7a06f8c5ad8cf81433d043fb3",
}
GENERATORS = {
    DC: {GRAPH + "/fixtures.py": "9342c760df1d776072c769ad7eac3a0618dd6143f256d10ce151d0e4e309ed58",
         DC + "/fixtures_holdout.py": "a91dac67b02c6e846812aaf1c5da2e1b678ddb4e146b2e919e5f337a206c4488"},
    SUCCESSOR: {POINTER + "/fixtures.py": "91269efbc44039ce0d8ded9c9e8effc3b8426d48789eaed5a8b9564e2b7b233f",
                SUCCESSOR + "/fixtures.py": "2b697e30880e4a78ba2d76d201df383579fd42df58e3ee8ba37bfe98255e7318"},
}
DISTANCE = "gce-v13-edit-distance/edit.cpp"
WIDTH = "capacity_misses/edit_width/matched.cpp"
SOURCES = {
    **{s: (GRAPH + "/solvers/" + s + ".cpp", []) for s in ("rollback", "block_dsu", "search", "rebuild")},
    **{s: (DC + "/solvers/" + s + ".cpp", []) for s in ("component_labels", "component_scan")},
    "pointer": (POINTER + "/solvers/pointer.cpp", []),
    "two-row": (DISTANCE, ["-DTWO_ROWS"]),
    "full-table": (DISTANCE, ["-DFULL_TABLE"]),
    "antidiagonal": (DISTANCE, ["-DANTIDIAGONAL"]),
    "s16carry": (WIDTH, ["-DCELL_BITS=16", "-DARITH_BITS=64", "-DCARRY_LEFT=1"]),
    "s32a64": (WIDTH, ["-DCELL_BITS=32", "-DARITH_BITS=64", "-DCARRY_LEFT=0"]),
    "bit-vector": (EDIT + "/bit-vector.cpp", []),
    "computed-wrong": (VERDICTS + "/solvers.cpp", ["-DCOMPUTED_WRONG"]),
    "immediate-wrong": (VERDICTS + "/solvers.cpp", ["-DIMMEDIATE_WRONG"]),
    **{s: margin.SOURCES[s] for s in ("coin-first", "accumulator", "frontier")},
}


def prior_pairs():
    seen = alternative_holdout.prior_pairs()
    rows = revision.read(alternative_holdout.ARCHIVE)["reference"]
    require(model.fingerprint(rows) == alternative_holdout.REFERENCE, "changed alternatives")
    seen.update((r["binary_sha256"], r["input_sha256"]) for r in rows)
    require(model.fingerprint(sorted(seen)) == PRIOR, "different earlier solver/input pairs")
    return seen


def metadata(sources, panel):
    names = ("registration.json", "evidence/infrastructure.json", "cases.json" if panel in GENERATORS else "plan.json")
    blobs = {name: deadline.read(sources, panel + "/" + name) for name in names}
    require(model.fingerprint({k: digest(v) for k, v in blobs.items()}) == PINS[panel], "different worker registration")
    docs = {k: model.decode_report(v) for k, v in blobs.items()}
    if panel not in GENERATORS:
        reg = docs["registration.json"]
        require(digest(blobs["plan.json"]) == reg["payload"]["plan.json"]
                and docs["plan.json"]["controller"] == reg["base_files"]["controller"], "different worker plan")
    return docs


def graphs(sources, panel, docs):
    reg = docs["registration.json"]
    cases = {}
    for path, sha in GENERATORS[panel].items():
        # These four pinned pure Python fixtures produce both stdin and oracle.
        namespace = {}
        exec(compile(verified(deadline.read(sources, path), sha), path, "exec"), namespace)
        cases.update(namespace["fixtures" if panel == DC else "cases"]())
    for name, item in cases.items():
        spec = docs["cases.json"][name]
        verified(item["stdin"].encode(), spec["stdin_sha256"])
        verified(item["expected_stdout"].encode(), spec["stdout_sha256"])
        for identity, sha in reg["request_sha256"].items():
            key, solver, ms, mode = json.loads(identity)
            if key != name or mode != "correct" or solver not in SOURCES:
                continue
            if panel == DC:
                if name != "dc-tree" and solver not in ("component_labels", "component_scan"):
                    continue
                ample, kind = 4000, "full-clock"
            else:
                ample, kind = 1000, "off-limit"
            control = json.dumps([key, solver, ample, kind], separators=(",", ":"))
            require(spec["limits_ms"] == [ms], "different graph limit")
            yield name, solver, spec["problem_id"], item, {ms: sha, ample: reg["request_sha256"][control]}


def grid(docs):
    plan = docs["plan.json"]
    for name, item in plan["inputs"].items():
        if name == plan["protocol"].get("target"):
            continue
        levels = item["limits_ms"]
        require(levels == sorted(set(levels)) and len(levels) == 4, "different limit grid")
        for solver, sha in plan["binaries"].items():
            require(sha == docs["registration.json"]["payload"]["bin/" + solver], "different solver")
            if solver in SOURCES:
                yield name, solver, plan["protocol"].get("problem_id", "edit-live"), item, dict.fromkeys(levels)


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
    graph = panel in GENERATORS
    require(host["exit"] == 0 and host["archive_sha256"] == reg["archive_sha256"]
            and machine["cpu_platform"] == "AMD Milan" and machine["machine_type"] == "n2d-standard-4"
            and machine["threads_per_core"] == 1 and place["phase"] == boot
            and place["boot_sha256"] == host["boot_sha256"] not in seen
            and place["affinity" if graph else "cpus"] == [1] and place["cpuset"] == place["siblings"] == "1"
            and before[0] == after[0] == "cpu1" and before[8] == after[8]
            and place["plan_sha256"] == reg["payload"]["plan.json"] and len(records) == reg["expected_rows"]["."],
            "different worker host or plan")
    seen.add(place["boot_sha256"])
    if graph:
        require(place["controller_sha256"] == reg["payload"]["controller"], "different graph controller")
    else:
        traces = [(i, lines) for i, arm, lines in traces if arm == "native"]
    for i, (raw, (ordinal, events)) in enumerate(zip(records, traces, strict=True)):
        trial = model.decode_report(raw)
        require(uint(ordinal, "ordinal") == i == uint(trial["index"], "index"), "different worker order")
        if graph:
            if trial["arm"] != "native":
                continue
            name, solver, ms, mode = trial["cell"]
            if mode not in ("correct", "full-clock" if panel == DC else "off-limit"):
                continue
            identity = json.dumps(trial["cell"], separators=(",", ":"))
            require((panel == SUCCESSOR or trial["endpoint"] == "native")
                    and reg["request_sha256"][identity] == trial["request_sha256"], "different graph request")
            rep, request, response = trial["rep"], trial, trial["result"]
        else:
            rep, name, solver, ms = trial["cell"]
            request = trial["requests"]["native"]
            response = request["receipt"]
        margin.native_exec(events)
        yield i, (rep, name, solver, ms), response, request


def attach(sources, panel, docs, selected, seen):
    for boot in deadline.BOOTS:
        for i, (rep, name, solver, ms), response, request in journal(sources, panel, docs, boot, seen):
            if (name, solver) not in selected:
                continue
            row, limits = selected[name, solver]
            c = limits[ms]
            if c["request_sha256"] is None:
                c["request_sha256"] = request["request_sha256"]
            require(request["request_sha256"] == c["request_sha256"], "changed worker request")
            outcome = deadline.receipt(response, request["stdout"], row, ms, c["boundary"] == "ample")
            c["trials"].append(dict(outcome, boot=boot, index=i, rep=uint(rep, "rep"),
                                    native_sha256=model.fingerprint(request)))
    for row, limits in selected.values():
        for c in limits.values():
            require([(t["boot"], t["rep"]) for t in c["trials"]]
                    == [(b, r) for b in deadline.BOOTS for r in range(3)], "missing native repetition")
        ample = [t["cpu_ns"] for t in row["ample"].pop("trials")]
        if panel not in GENERATORS:
            require(row["ample"]["limit_ms"] * 1_000_000 >= 2 * max(ample), "insufficient completion headroom")
        row.update(gce_samples_ns=ample[:3], peer_samples_ns=ample[3:])


def references(sources):
    prior, rows, seen, hashes = prior_pairs(), [], set(), {}
    for path, sha in HEADERS.items():
        verified(margin.source(sources, path), sha)
    for panel in PINS:
        docs = metadata(sources, panel)
        selected = {}
        cases = graphs(sources, panel, docs) if panel in GENERATORS else grid(docs)
        for name, solver, problem, item, requests in cases:
            case = f"{panel}/{name}/{solver}"
            src = SOURCES[solver][0]
            if src not in hashes:
                hashes[src] = digest(margin.source(sources, src))
            key = digest(item["stdin"].encode())
            binary = docs["registration.json"]["payload"]["bin/" + solver]
            require((binary, key) not in prior, "reused worker solver/input")
            prior.add((binary, key))
            oracle = output = item["expected_stdout"]
            if solver == "computed-wrong":
                output = f"{int(oracle) + 1}\n"
            elif solver == "immediate-wrong":
                output = "-1\n"
            ample = max(requests)
            limits = {ms: deadline.cell(case, "ample" if ms == ample else str(ms), ms, req)
                      for ms, req in requests.items()}
            row = dict(case=case, panel=panel, problem=problem, solver=solver, language="CPP20",
                       binary_sha256=binary, source_sha256=hashes[src], input_sha256=key, stdin=item["stdin"],
                       oracle=oracle, oracle_sha256=digest(oracle.encode()), output=output,
                       expected_sha256=digest(output.encode()), ample=limits[ample],
                       limits=[limits[ms] for ms in sorted(limits) if ms != ample])
            selected[name, solver] = row, limits
            rows.append(row)
        attach(sources, panel, docs, selected, seen)
    require(model.fingerprint(rows) == REFERENCE, "changed worker references")
    return rows


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different worker holdout")
    opts = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def copy(name, sha):
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(verified(margin.source(args.sources, name), sha))
            return dest

        for name, sha in HEADERS.items():
            copy(name, sha)
        binaries = {}
        for row in rows:
            key = row["binary_sha256"]
            if key not in binaries:
                name, defines = SOURCES[row["solver"]]
                src, target = copy(name, row["source_sha256"]), root / "Main"
                subprocess.run(["g++", *opts, "-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none",
                                *defines, src, "-o", target], check=True)
                binaries[key] = verified(target.read_bytes(), key)
            elf = binaries[key]
            require(all(margin.request_sha(row, elf, c["limit_ms"]) == c["request_sha256"]
                        for c in (row["ample"], *row["limits"])), "different worker HTTP request")
            yield row, elf, verified(row["stdin"].encode(), row["input_sha256"])
