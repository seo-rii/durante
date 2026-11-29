"""Replay the fixed sampled-load rule against separately collected ordinary judging outcomes."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import runpy
import tarfile

HERE = Path(__file__).resolve().parent
common = runpy.run_path(str(HERE.parent / "access_sample/study.py"))
read_sample, validate_sample, require, sha, uint, digest = (common[k] for k in
    ("read_sample", "validate_sample", "require", "sha", "uint", "digest"))
AC, TLE = "Accepted", "Time Limit Exceeded"
ARMS = ("native", "baseline", "candidate")


def classify(plan, sample, pid):
    validate_sample(sample, pid)
    sites = [s["offset"] for s in sample["sites"] if s["pairs"] >= plan["minimum_pairs"] and
             s["far_pairs"] * plan["far_denominator"] >= s["pairs"] * plan["far_numerator"]]
    return dict(loads=sample["loads"], pairs=sample["pairs"], far_pairs=sample["far_pairs"],
                sites=len(sample["sites"]), triggering_offsets=sites)


def samples(plan, path):
    rows = {}
    pids = set()
    expected = {(k, s, i) for k in plan["inputs"] for s in plan["solvers"] for i in range(plan["repetitions"])}
    files = {"output/samples/%s-%s-%d.json" % k for k in expected}
    with tarfile.open(path) as tar:
        names = [m.name for m in tar if m.isfile()]
        require(len(names) == len(set(names)) and set(names) == files | {"output/trials.jsonl", "output/platform.json"},
                "unexpected or missing guest files")
        host = read_sample(tar.extractfile("output/platform.json").read())
        require(host["affinity"] == [1] and host["siblings"] == "1" and digest(host["boot_sha256"]), "wrong guest placement")
        for line in tar.extractfile("output/trials.jsonl"):
            row = read_sample(line)
            key = row["input"], row["solver"], row["rep"]
            require(key in expected and key not in rows and uint(row["rep"]) and uint(row["cpu"]) and row["cpu"] == 1
                    and uint(row["pid"], 1) and row["pid"] not in pids, "invalid or duplicate guest trial")
            case, solver, _ = key
            require(row["elf_sha256"] == plan["solvers"][solver] and row["stdin_sha256"] == plan["inputs"][case]["stdin"]
                    and row["stdout_sha256"] == plan["inputs"][case]["stdout"], "different ELF, input or output")
            raw = read_sample(tar.extractfile("output/samples/%s-%s-%d.json" % key).read())
            rows[key] = classify(plan, raw, row["pid"])
            pids.add(row["pid"])
    require(set(rows) == expected, "missing sampler repetition")
    return host, rows


def labels(plan, folder):
    all_rows = defaultdict(dict)
    for boot, expected_hash in plan["native_evidence"].items():
        path = folder / (boot + ".tar.gz")
        require(sha(path.read_bytes()) == expected_hash, "wrong ordinary HTTP archive")
        with tarfile.open(path) as tar:
            for line in tar.extractfile("output/trials.jsonl"):
                row = json.loads(line)
                case, solver, ms, mode = row["cell"]
                if case not in plan["inputs"] or ms != 96 or mode != "correct":
                    continue
                arm, rep, result = row["arm"], row["rep"], row["result"]
                group = all_rows[case, solver, boot, rep]
                require(solver in plan["solvers"] and arm in ARMS and arm not in group and uint(rep)
                        and rep < 3 and result["status"] in (AC, TLE), "invalid ordinary trial")
                confirmation = result.get("work_measurement_confirmation")
                first = 0
                if confirmation:
                    version = confirmation["version"]
                    require(arm != "native" and version in (1, 2) and (version != 2 or arm == "candidate"),
                            "unexpected confirmation evidence")
                    route = "clock_crossing" if version == 1 else "completed_cpu"
                    first = confirmation["raw_cpu_time_ns"]
                    require(uint(first, 1), "missing first-attempt CPU")
                elif result.get("work_measurement_judgment"):
                    require(arm != "native" and result["verdict_source"] == "durante_judge" and
                            result["work_measurement"]["complete"] and result["work_measurement_judgment"]["verdict"] == result["status"],
                            "invalid direct verdict")
                    route = "direct"
                else:
                    require(arm == "native", "registered case skipped the clock")
                    route = "native"
                require(uint(result["cpu_time_ns"], 1) and uint(row["elapsed_ns"], 1), "missing ordinary costs")
                group[arm] = dict(route=route, verdict=result["status"], first_cpu_ns=first,
                                  final_cpu_ns=result["cpu_time_ns"], elapsed_ns=row["elapsed_ns"])
    expected = {(k, s, b, i) for k in plan["inputs"] for s in plan["solvers"] for b in plan["native_evidence"] for i in range(3)}
    require(set(all_rows) == expected and all(set(v) == set(ARMS) for v in all_rows.values()), "incomplete ordinary panel")
    return all_rows


def comparison(rows, triggered):
    counts = {name: Counter() for name in ("native", "baseline", "corrected", "or", "replace")}
    for triple in rows:
        native, baseline, corrected = (triple[k] for k in ARMS)
        for name, trial in (("native", native), ("baseline", baseline), ("corrected", corrected)):
            c = counts[name]
            c["trials"] += 1
            c[trial["route"]] += 1
            c["first_cpu_ns"] += trial["first_cpu_ns"]
            c["final_cpu_ns"] += trial["final_cpu_ns"]
            c["elapsed_ns"] += trial["elapsed_ns"]
            c["accepted" if trial["verdict"] == AC else "timed_out"] += 1
            if name != "native":
                c["direct_native_disagreements"] += trial["route"] == "direct" and trial["verdict"] != native["verdict"]
        for name in ("or", "replace"):
            c = counts[name]
            c["trials"] += 1
            was_deferred = corrected["route"] != "direct"
            crossed = "clock_crossing" in (baseline["route"], corrected["route"])
            already_confirm = crossed or (name == "or" and was_deferred)
            if triggered is None and not already_confirm:
                c["unresolved"] += 1
                continue
            defer = already_confirm or triggered
            if defer:
                c["would_confirm"] += 1
                c["additional_over_corrected"] += not was_deferred
                c["native_ac_on_confirmation"] += native["verdict"] == AC
                c["baseline_direct_disagreements_deferred"] += baseline["route"] == "direct" and baseline["verdict"] != native["verdict"]
            else:
                c["would_direct"] += 1
                c["removed_corrected_confirmations"] += was_deferred
                c["would_direct_disagreements"] += baseline["verdict"] != native["verdict"]
    return counts


def replay(guest, evidence):
    raw = (HERE / "protocol.json").read_bytes()
    plan = json.loads(raw)
    require(sha(raw) == json.loads((HERE / "registration.json").read_bytes())["payload"]["protocol.json"],
            "changed registered protocol")
    host, observed = samples(plan, guest)
    cloud = json.loads((HERE / "evidence/cloud.json").read_bytes())
    registered = cloud["registration"]
    registration = (HERE / "registration.json").read_bytes()
    require(registered["commit"] == registered["remote_head"] == "431a9e46a3e1c0c8fde0a0481d880dfbc4957c29"
            and registered["registration_sha256"] == sha(registration)
            and registered["payload_sha256"] == json.loads(registration)["archive_sha256"], "different guest source")
    archive_sha = sha(guest.read_bytes())
    report = cloud["raw"]
    require(report["remote_sha256"] == report["local_sha256"] == archive_sha
            and report["boot_sha256"] == host["boot_sha256"] and report["rows"] == len(observed)
            and cloud["platform"]["cpu_platform"] == "AMD Milan" and cloud["platform"]["threads_per_core"] == 1,
            "different guest or incomplete transfer")
    cleanup = cloud["independent_cleanup"]
    require(cleanup["instances"] == cleanup["disks"] == 404 and cleanup["key_absent"] is True,
            "missing independent guest cleanup")
    refs = labels(plan, evidence)
    totals = defaultdict(Counter)
    cells = []
    for case in plan["inputs"]:
        for solver in plan["solvers"]:
            repetitions = [observed[case, solver, i] for i in range(plan["repetitions"])]
            flags = {bool(r["triggering_offsets"]) for r in repetitions}
            triggered = next(iter(flags)) if len(flags) == 1 else None
            rows = [refs[case, solver, b, i] for b in plan["native_evidence"] for i in range(3)]
            counts = comparison(rows, triggered)
            for key, value in counts.items():
                totals[key].update(value)
            trials = [dict(boot=b, rep=i, native=refs[case, solver, b, i]["native"]["verdict"],
                           baseline={k: refs[case, solver, b, i]["baseline"][k] for k in ("route", "verdict")},
                           corrected={k: refs[case, solver, b, i]["candidate"][k] for k in ("route", "verdict")})
                      for b in plan["native_evidence"] for i in range(3)]
            cells.append(dict(input=case, solver=solver, trigger=triggered, samples=repetitions,
                              trials=trials, comparison=counts))
    return dict(boot_sha256=host["boot_sha256"], guest_archive_sha256=archive_sha, cells=cells, totals=dict(totals))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("guest", type=Path)
    cli.add_argument("evidence", type=Path)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    result = replay(args.guest, args.evidence)
    if args.verify:
        require(result == json.loads((HERE / "results.json").read_bytes()), "published locality result differs")
        print("Verified 45 address samples and 90 three-arm ordinary judging trials.")
    else:
        print(json.dumps(result, indent=2))
