"""Join complete archived address samples, static loop witnesses and separately timed native controls."""
from collections import Counter
from itertools import permutations
from pathlib import Path
from statistics import median
import argparse
import json
import runpy
import sys
import tarfile
import tempfile

from chain import scan

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "successor_locality"
sys.path.insert(0, str(PRIOR))
parent = runpy.run_path(str(PRIOR / "replay.py"))
sys.path.pop(0)
require = parent["require"]
sha = parent["sha"]
ARMS = ("native", "dynamorio", "sampled")
FREEZE = "97468715df909360c44085bb17bcf6e53c89c9e4"


def load(name):
    return json.loads((HERE / name).read_bytes())


def forecast(repetitions, witnesses):
    flags = [any(witnesses[pc] is not None for pc in offsets) for offsets in repetitions]
    return flags[0] if len(set(flags)) == 1 else None


def confusion(cells):
    stats = Counter()
    for c in cells:
        for slow in c["native_over_limit"]:
            hit = c["flag"]
            if hit is None:
                stats["unstable"] += 1
            elif hit:
                stats["flagged_slow" if slow else "flagged_fast"] += 1
            else:
                stats["clear_slow" if slow else "clear_fast"] += 1
    return {k: stats[k] for k in ("flagged_slow", "flagged_fast", "clear_slow", "clear_fast", "unstable")}


def new_observations(plan, reg, cloud, raw):
    expected = {(r, case, "walk"+str(lane), arm) for r in range(6) for case in plan["inputs"]
                for lane in plan["lanes"] for arm in ARMS}
    expected_names = {f"output/samples/{case}-{solver}-{rep}.json" for rep, case, solver, arm in expected if arm == "sampled"}
    files = {r["file"]: r["sha256"] for r in reg["files"]}
    fixture = json.loads((PRIOR / "protocol.json").read_bytes())["inputs"]
    require(cloud["raw"]["local_sha256"] == cloud["raw"]["remote_sha256"] == sha(raw.read_bytes()) and
            cloud["raw"]["rows"] == len(expected), "wrong cloud archive")
    values = {}
    pids = set()
    with tarfile.open(raw) as tar:
        members = [m.name for m in tar if m.isfile()]
        require(len(members) == len(set(members)) and set(members) == expected_names | {"output/platform.json", "output/trials.jsonl"},
                "incomplete or duplicated guest files")
        host = json.load(tar.extractfile("output/platform.json"))
        require(host == dict(affinity=[1], siblings="1", boot_sha256=cloud["raw"]["boot_sha256"]), "wrong guest boot")
        order = []
        for line in tar.extractfile("output/trials.jsonl"):
            row = parent["read_sample"](line)
            rep, case, solver, arm = key = tuple(row[k] for k in ("rep", "input", "solver", "arm"))
            require(key in expected and key not in values and type(rep) is int and row["cpu"] == 1 and
                    parent["uint"](row["pid"], 1) and row["pid"] not in pids and
                    parent["uint"](row["cpu_us"], 1) and parent["uint"](row["elapsed_ns"], 1), "unexpected trial")
            require(row["elf_sha256"] == files["bin/"+solver] and row["stdout_sha256"] == fixture[case]["stdout"],
                    "different ELF or target stdout")
            pids.add(row["pid"])
            order.append(key)
            offsets = []
            if arm == "sampled":
                receipt = parent["read_sample"](tar.extractfile(f"output/samples/{case}-{solver}-{rep}.json").read())
                offsets = parent["classify"](plan, receipt, row["pid"])["triggering_offsets"]
            values[key] = dict(cpu_us=row["cpu_us"], elapsed_ns=row["elapsed_ns"], offsets=offsets)
    pairs = [(k, "walk"+str(n)) for k in plan["inputs"] for n in plan["lanes"]]
    expected_order = [(rep, case, solver, arm) for rep, arms in enumerate(permutations(ARMS))
                      for case, solver in (pairs if rep % 2 == 0 else reversed(pairs)) for arm in arms]
    require(order == expected_order, "missing or unbalanced trial sequence")
    return values


def diagnosis(archive, cells, plan, binary_hashes, classify):
    with tempfile.TemporaryDirectory() as temp, tarfile.open(archive) as tar:
        all_witnesses = {}
        for solver in binary_hashes:
            offsets = {pc for c in cells if c["solver"] == solver for r in c["candidate_offsets"] for pc in r}
            data = tar.extractfile("bin/"+solver).read()
            require(sha(data) == binary_hashes[solver], "different analyzed ELF")
            elf = Path(temp)/solver
            elf.write_bytes(data)
            all_witnesses[solver] = classify(elf, offsets, plan)
        for c in cells:
            c["flag"] = forecast(c["candidate_offsets"], all_witnesses[c["solver"]])
    return {s: {hex(k): v for k, v in w.items()} for s, w in all_witnesses.items()}


def versions(expected):
    historical = {"original": expected, "image-base": "8a1054e7068e26a8584c0320f5563e7772267c1b19deaf7c9dd9b14fba1851b9"}
    scanners = {}
    with tarfile.open(HERE/"evidence/analyzers.tar.gz") as archive, tempfile.TemporaryDirectory() as temp:
        for name, digest in historical.items():
            data = archive.extractfile(name+".py").read()
            require(sha(data) == digest, "wrong historical analyzer")
            path = Path(temp)/(name+".py")
            path.write_bytes(data)
            scanners[name] = runpy.run_path(str(path))["scan"]
    return scanners


def analyze(archive, cells, plan, hashes, scanners):
    earlier = {}
    for name, classify in scanners.items():
        diagnosis(archive, cells, plan, hashes, classify)
        earlier[name] = confusion(cells)
    witnesses = diagnosis(archive, cells, plan, hashes, scan)
    return dict(witnesses=witnesses, cells=cells, outcomes=confusion(cells), earlier=earlier)


def replay(original, new, ordinary):
    plan = load("protocol.json")
    reg = load("registration.json")
    cloud = load("evidence/cloud.json")
    repeat = load("evidence/repeat-cloud.json")
    require(cloud["registration"]["commit"] == cloud["registration"]["remote_head"] == FREEZE and
            cloud["registration"]["registration_sha256"] == sha((HERE/"registration.json").read_bytes()) and
            cloud["registration"]["payload_sha256"] == reg["archive_sha256"] == sha(new.read_bytes()) and
            plan["parent_payload_sha256"] == sha(original.read_bytes()), "different freeze or payload")
    registered = {r["file"]: r["sha256"] for r in reg["sources"] + reg["files"]}
    for source in ("queries.cpp", "prepare.py", "guest.py", "protocol.json"):
        require(sha((HERE/source).read_bytes()) == registered[source], "different registered source: "+source)
    amendment = load("analysis-registration.json")
    require(amendment["original_registration"] == FREEZE and amendment["file"] == "chain.py"
            and amendment["sha256"] == sha((HERE/"chain.py").read_bytes()) and
            cloud["prior_to_analysis"]["remote_head"] == "cb130690f2dfc184ac52966c4a3e1e18f6af9edb",
            "different corrected classifier")
    require(repeat["registration"]["commit"] == repeat["registration"]["remote_head"] == amendment["image_base_only_revision"]
            and repeat["registration"]["registration_sha256"] == cloud["registration"]["registration_sha256"]
            and repeat["registration"]["payload_sha256"] == reg["archive_sha256"]
            and repeat["raw"]["boot_sha256"] != cloud["raw"]["boot_sha256"]
            and repeat["prior_to_analysis"]["remote_head"] == "b3ad13e5c17107526a3a94ee3324836c0f12c03f",
            "wrong repeat source or boot")
    for boot in (cloud, repeat):
        require(boot["platform"]["cpu_platform"] == "AMD Milan" and boot["platform"]["threads_per_core"] == 1 and
                boot["guest_exit"]["returncode"] == 0 and boot["cleanup"]["instance_http"] == boot["cleanup"]["boot_disk_http"] == 404
                and boot["cleanup"]["key_removed"] is True and boot["independent_cleanup"]["instances"] == boot["independent_cleanup"]["disks"] == 404
                and boot["independent_cleanup"]["key_absent"] is True, "missing guest lifecycle evidence")
    previous = parent["replay"](PRIOR/"evidence/guest.tar.gz", ordinary)
    require(previous == json.loads((PRIOR/"results.json").read_bytes()), "changed source study")
    archive = [dict(input=c["input"], solver=c["solver"], native_over_limit=[t["native"] == parent["TLE"] for t in c["trials"]],
                    candidate_offsets=[r["triggering_offsets"] for r in c["samples"]]) for c in previous["cells"]]
    old_hashes = json.loads((PRIOR/"protocol.json").read_bytes())["solvers"]
    scanners = versions(registered["chain.py"])
    data = dict(archived=analyze(original, archive, plan, old_hashes, scanners))
    new_hashes = {"walk"+str(n): registered["bin/walk"+str(n)] for n in plan["lanes"]}
    for phase, lifecycle, raw in (("first", cloud, "guest.tar.gz"), ("repeat", repeat, "repeat.tar.gz")):
        observations = new_observations(plan, reg, lifecycle, HERE/"evidence"/raw)
        data[phase] = heldout(new, plan, new_hashes, scanners, observations)
    return data


def heldout(new, plan, new_hashes, scanners, observations):
    new_cells = []
    totals = Counter()
    for case in plan["inputs"]:
        for n in plan["lanes"]:
            solver = "walk"+str(n)
            runs = {a: [observations[r, case, solver, a] for r in range(6)] for a in ARMS}
            cpu = {a: [r["cpu_us"] for r in rows] for a, rows in runs.items()}
            for a in ARMS:
                totals[a] += sum(cpu[a])
            new_cells.append(dict(input=case, solver=solver,
                                  candidate_offsets=[r["offsets"] for r in runs["sampled"]],
                                  cpu_us=cpu, median_cpu_us={k: median(v) for k, v in cpu.items()},
                                  native_over_limit=[v > plan["native_limit_us"] for v in cpu["native"]]))
    result = analyze(new, new_cells, plan, new_hashes, scanners)
    result.update(cpu_us_sums=dict(totals), sampled_over_native=totals["sampled"]/totals["native"],
                  sampled_over_dynamorio=totals["sampled"]/totals["dynamorio"])
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("original", "new", "ordinary"):
        cli.add_argument(arg, type=Path)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    result = replay(args.original, args.new, args.ordinary)
    if args.verify:
        require(result == load("results.json"), "published results differ from replay")
        print("Verified 45 archived samples, 90 ordinary judgment controls, 216 new process runs and both binary sets.")
    else:
        print(json.dumps(result, indent=2))
