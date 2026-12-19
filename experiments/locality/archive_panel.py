"""Reconstruct two registered C++ and Rust GCE studies from their original artifacts."""
import base64
from collections import Counter, defaultdict
import gzip
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import tarfile


AONOHAKO = "355813230ed0b1811373726aa9884ba99d304849"
ROOT = "docs/durante/gce-v12-clock-transfer/"
V11 = "docs/durante/gce-v11-cpp20-accuracy/corpus/"
INDEX = "809861a02942a7c54dfcc322764b9c39ebee3eb8388756854855ea1d5b0f9e58"
# Pin the four previous panels without their estimates or timing labels.
EXCLUDED = "bb9d5ba37b99a9364686b26ff8e5ef5769b3da445eff2314dbddc763974f7c1d"
# Each pinned platform record binds its guest's plan and payload archive
# (C++) or protocol and native dataset (Rust). Receipts are separate in C++.
CPP = {
    "v12": ("b7ad97238a735253dcfa9cb1af1c8ec78882de65ceb2ba30d896615650bc79ca",
            "616bb8442b71f1437933e4bbfd5f87fa90996ce43056d203a96f6afdb0ef03a9"),
    "scale": ("e1f5b5df4f434aef456a799505b76778c0aabb53dcd6dbca23e20023668b0432",
              "d24c7faa43416b6fbb862a2f7c23508955b58f5d141f44c02dc7bc53e1f94022"),
}
RUST = {
    "rust": "cd0f227f770e85c8c6c6d0771b43e8502890eca9fbdd66c8322c659d556be768",
    "rust_holdout": "99a6f47b512c296919c36596d11697ae2c382d2e57a1770e8ad8d6f316593651",
}
EXPECTED = {"v12": 21, "scale": 2, "rust": 15, "rust_holdout": 3}


def check(ok, what):
    if not ok:
        raise ValueError(what)


def digest(raw):
    return sha256(raw).hexdigest()


def verified(raw, expected):
    check(digest(raw) == expected, "digest mismatch for " + expected)
    return raw


def git(repo, path, revision=AONOHAKO):
    return subprocess.check_output(["git", "-C", repo, "show", revision + ":" + path],
                                   env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1"))


def exclusions(existing):
    rows = []
    keys = ("problem", "source_sha256", "binary_sha256", "input_sha256")
    for stem in ("native216", "fresh128", "atlas512", "refine128"):
        with (existing / (stem + ".jsonl")).open() as stream:
            next(stream)
            rows.extend([r[k] for k in keys] for r in map(json.loads, stream))
    verified(json.dumps(sorted(rows), separators=(",", ":")).encode(), EXCLUDED)
    return dict(zip(keys, map(set, zip(*rows))))


def read_members(archive, archive_digest, rows):
    # Read only the files listed in the authenticated registration.
    wanted = {r[k + "_path"]: r[k + "_sha256"] for r in rows for k in ("binary", "stdin", "stdout")}
    files = {}
    with archive.open("rb") as source:
        check(file_digest(source, "sha256").hexdigest() == archive_digest, "wrong payload archive")
        source.seek(0)
        with tarfile.open(fileobj=source, mode="r|gz") as tar:
            for member in tar:
                name = member.name
                if name in wanted:
                    check(member.isfile() and member.size <= 32 << 20 and name not in files, name)
                    files[name] = verified(tar.extractfile(member).read(), wanted[name])
    check(files.keys() == wanted.keys(), "missing registered payload members")
    return files


def request_digest(binary, stdin, stdout, scale):
    # Native requests from gce-v12-clock-transfer/{,scale/}guest.py.
    request = {"lang": "CPP20", "binaries": [{"name": "Main", "mode": "exec",
               "data_b64": base64.b64encode(binary).decode("ascii")}],
               "stdin": stdin.decode(), "expected_stdout": stdout.decode(),
               "limits": {"time_ms": 30000, "wall_time_ms": 60000,
                          "memory_mb": 768, "output_bytes": 8 << 20}, "emit_logs": True}
    if scale:
        request["capture_limits"] = {"stdout_bytes": 1 << 20}
    return digest(json.dumps(request, separators=(",", ":")).encode())


def cpp_panel(aonohako, durante, root, panel, excluded):
    scale = panel == "scale"
    prefix = ROOT + ("scale/" if scale else "")
    platform_hash, receipt_hash = CPP[panel]
    platform = json.loads(verified(git(aonohako, prefix + "platform.json"), platform_hash))
    host, guest = platform["gce"], platform["guest"]
    check(host["cpu_platform"] == "AMD Milan" and host["threads_per_core"] == 1 and
          guest["cpu"] == 1 and guest["worker_affinities"]["native"] == [1] and
          guest["cpuset_cpus_effective"] == guest["cpu1_thread_siblings"] == "1", panel)
    plan = json.loads(verified(git(aonohako, prefix + "plan.json"), guest["plan_sha256"]))
    check(plan["cases_sha256"] == guest["cases_sha256"], panel)
    rows = json.loads(verified(git(aonohako, prefix + "cases.json"), plan["cases_sha256"]))
    old = json.loads(verified(git(aonohako, V11 + "cases.json"), INDEX))
    sources = {r["program"]: r["source_sha256"] for r in old}
    paths = {Path(p).stem: p for p in plan["sources_sha256"]["durante"] if p.endswith(".cpp")}
    sources.update({name: plan["sources_sha256"]["durante"][p] for name, p in paths.items()})
    # Exclude source reuse before opening the timing receipts.
    rows = [r for r in rows if sources[r["program"]] not in excluded["source_sha256"]]
    check(len(rows) == EXPECTED[panel], panel + " eligibility")
    for name in {r["program"] for r in rows}:
        if name in paths:
            source = git(durante, paths[name], plan["durante_commit"])
        else:
            base = (V11 + "sources/" if name in ("cycle_walk", "mod_inverse", "branch_scan")
                    else "internal/durante/reference/fixtures/")
            source = git(aonohako, base + name + ".cpp")
        verified(source, sources[name])
    files = read_members(root / "payload.tar.gz", platform["payload_archive_sha256"], rows)
    receipts = verified(git(aonohako, prefix + "receipts.jsonl.gz"), receipt_hash)
    trials = defaultdict(list)
    for entry in map(json.loads, gzip.decompress(receipts).splitlines()):
        if entry["kind"] == "native":
            trials[entry["case_id"]].append(entry)
    for r in rows:
        name, program = r["case_id"], r["program"]
        binary, stdin, stdout = (verified(files[r[k + "_path"]], r[k + "_sha256"])
                                 for k in ("binary", "stdin", "stdout"))
        request = request_digest(binary, stdin, stdout, scale)
        runs = sorted(trials[name], key=lambda x: x["rep"])
        check([run["rep"] for run in runs] == list(range(1, 8)), name)
        samples = []
        for run in runs:
            receipt = run["receipt"]
            cpu = receipt["cpu_accounting"]
            check(all(run[k] == r[k] for k in ("program", "binary_sha256", "stdin_sha256", "stdout_sha256"))
                  and run["request_sha256"] == request and run["execs"]
                  and all(exe["cpu"] == 1 for exe in run["execs"])
                  and receipt["status"] == "Accepted" and receipt["verdict_source"] == "stdout"
                  and receipt["exit_code"] == 0 and cpu["selected_source"] == "wait_rusage"
                  and receipt["cpu_time_ns"] == cpu["wait_target_ns"] ==
                  cpu["wait_user_ns"] + cpu["wait_system_ns"] - cpu["rusage_baseline_ns"], name)
            samples.append(receipt["cpu_time_ns"])
        yield dict(panel=panel, case=panel + "/" + name, problem=program, language="CPP20",
                   request_sha256=request, registration_sha256=guest["plan_sha256"],
                   binary_sha256=r["binary_sha256"], input_sha256=r["stdin_sha256"],
                   source_sha256=sources[program], expected_sha256=r["stdout_sha256"],
                   reference="aonohako_wait_rusage", gce_samples_ns=samples), binary, stdin


def rust_panel(root, panel):
    holdout = panel == "rust_holdout"
    study = root / "holdout" if holdout else root
    payload = study / "payload/holdout" if holdout else study / "payload"
    result = study / "ops/result"
    host = json.loads(verified((study / "ops/platform.json").read_bytes(), RUST[panel]))
    check(host["target"] == "compute_engine" and host["cpu_platform"] == "AMD Milan"
          and host["threads_per_core"] == host["benchmark_cpu"] == 1 and host["collector_exit"] == 0, panel)
    protocol = json.loads(verified((payload / "protocol.json").read_bytes(), host["protocol_sha256"]))
    data = json.loads(verified((result / "dataset.json").read_bytes(), host["dataset_sha256"]))
    check(data["protocol_sha256"] == host["protocol_sha256"] and data["complete"] is True
          and data["cpu"] == 1 and data["compiler"]["flags"][:2] == ["--edition", "2024"]
          and protocol["repetitions"] == 3, panel)
    source = payload if holdout else payload / "src"
    collection = "fixtures" if holdout else "corpus"
    corpus = json.loads(verified((payload / (collection + ".json")).read_bytes(),
                                 data[collection + "_sha256"]))
    fixtures = {(name, case["scale"]): case for name, item in corpus["programs"].items()
                for case in item["cases"]}
    trials = defaultdict(list)
    for index, run in enumerate(data["samples"], 1):
        name, scale, rep = run["workload_id"], run["scale"], run["repetition"]
        folder = result / "samples" / f"{index:02d}-{name}-{scale}-{rep}"
        trials[name, scale].append((run, folder))
    check(len(fixtures) == len(protocol["cases"]) == EXPECTED[panel]
          and trials.keys() == fixtures.keys(), panel)
    binaries = {}
    for name, identity in data["programs"].items():
        verified((source / (name + ".rs")).read_bytes(), identity["source_sha256"])
        binaries[name] = verified((result / "bin" / name / "Main").read_bytes(), identity["binary_sha256"])
    for spec in protocol["cases"]:
        name, scale = spec["workload_id"], spec.get("scale", 1)
        case = panel + "/" + name + "/" + str(scale)
        fixture = fixtures[name, scale]
        stdin = verified(fixture["stdin"].encode(), spec["input_sha256"])
        stdout = verified(fixture["stdout"].encode(), spec["expected_sha256"])
        binary = binaries[name]
        check(data["programs"][name]["source_sha256"] == spec["source_sha256"] ==
              corpus["programs"][name]["source_sha256"], case)
        runs = trials[name, scale]
        check([run["repetition"] for run, _ in runs] == [1, 2, 3], case)
        samples = []
        for run, folder in runs:
            check(all(run[k] == spec[k] for k in ("source_sha256", "input_sha256", "expected_sha256"))
                  and run["binary_sha256"] == data["programs"][name]["binary_sha256"]
                  and (folder / "stdin").read_bytes() == stdin, case)
            for phase in ("native_before", "native_after"):
                capture = folder / phase
                record = run[phase]
                check(json.loads((capture / "phase.json").read_bytes()) == record
                      and record["stdout_sha256"] == spec["expected_sha256"]
                      and (capture / "stdout").read_bytes() == stdout
                      and (capture / "stderr").stat().st_size == 0
                      and record["exit_code"] == 0
                      and record["cpu_time_ns"] == record["user_ns"] + record["system_ns"], case)
                samples.append(record["cpu_time_ns"])
        # These are standalone wait4 observations. There is no HTTP request.
        yield dict(panel=panel, case=case, problem=name, language="RUST2024",
                   request_sha256=None, registration_sha256=host["protocol_sha256"],
                   binary_sha256=data["programs"][name]["binary_sha256"], input_sha256=spec["input_sha256"],
                   source_sha256=spec["source_sha256"], expected_sha256=spec["expected_sha256"],
                   reference="standalone_wait4", gce_samples_ns=samples), binary, stdin


def iter_cases(aonohako, transfer, scale, rust, existing):
    existing = Path(existing).resolve()
    excluded = exclusions(existing)
    durante = existing.parents[1]
    groups = (cpp_panel(Path(aonohako), durante, Path(transfer), "v12", excluded),
              cpp_panel(Path(aonohako), durante, Path(scale), "scale", excluded),
              rust_panel(Path(rust), "rust"), rust_panel(Path(rust), "rust_holdout"))
    seen = set()
    totals = Counter()
    for group in groups:
        for meta, binary, stdin in group:
            identity = (meta["binary_sha256"], meta["input_sha256"])
            check(identity not in seen and all(meta[k] not in used for k, used in excluded.items()),
                  "overlap in " + meta["case"])
            check(all(type(n) is int and n > 0 for n in meta["gce_samples_ns"]), meta["case"])
            seen.add(identity)
            totals[meta["panel"]] += 1
            yield meta, binary, stdin
    check(totals == EXPECTED, "incomplete capture")
