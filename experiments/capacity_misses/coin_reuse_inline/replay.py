"""Validate inline and clean-call store telemetry and compare their collector CPU costs."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
prior = runpy.run_path(str(HERE.parent / "coin_reuse/replay.py"))
graph, require, sha, read = prior["graph"], prior["require"], prior["sha"], prior["read"]
FREEZE = "4c84a26f072008b85822e4956942c2521dc75629"
REGISTRATION = "d22a313d3751cd5310487dae250fda0e94fe7aae4f0d84d380b5b2b9e9d2dc32"
FIELDS = ("store_visits", "repeated_destinations", "top_repeats", "top_pc")


def registered():
    reg, plan = read(HERE / "registration.json"), read(HERE / "frozen.json")
    old_plan, old_reg = prior["registered"]()
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            sha((HERE / "frozen.json").read_bytes()) == reg["payload"]["plan.json"] and
            plan["protocol"] == read(HERE / "protocol.json") and plan["cases"] == old_plan["cases"] and
            plan["original_archive"] == old_reg["archive_sha256"], "incorrect register or changed workload")
    for key, digest in old_reg["payload"].items():
        if key != "plan.json":
            dest = {"guest.py": "reuse_base.py", "reuse.so": "clean.so"}.get(key, key)
            require(reg["payload"][dest] == digest, "different base input or client")
    for key,digest in plan["source_sha256"].items():
        require(sha((HERE / key).read_bytes()) == digest, "changed test source")
    require(reg["payload"]["guest.py"] == plan["source_sha256"]["guest.py"] and
            all(reg["payload"][k] == v for k,v in plan["clients"].items()), "wrong guest or client hashes")
    return plan, reg


def telemetry(archive, rows, plan, historic):
    by_name = {}
    files = {m.name for m in archive if m.name.startswith("output/reuse-")}
    for r in rows:
        if r["arm"] not in ("clean","inline"):
            require("reuse_sha256" not in r, "unexpected secondary client")
            continue
        require(r["reuse_sha256"] == plan["clients"][r["arm"]+".so"], "incorrect installed client")
        filename = f"output/reuse-{r['index']:03d}.json"
        require(filename in files, "missing expected telemetry")
        files.remove(filename)
        data = json.load(archive.extractfile(filename))
        case = r["case"]
        old = historic[case]
        require(set(data) == set(FIELDS) and all(type(data[k]) is int and data[k] == old[k] for k in FIELDS),
                "different original/clean/inline auxiliary measurement")
        by_name[case] = data
    require(not files and set(by_name) == set(plan["cases"]), "extra/missing store records")
    return by_name


def cost(rep, clean, inline):
    require(all(len(seq) == 3 and min(seq) > 0 for seq in (rep, clean, inline)), "three positive CPU samples required")
    return Fraction(median(inline), median(clean)), Fraction(median(inline), median(rep))


def verify_boot(phase, cloud, plan, reg, prior_result, old_plan, old_counters):
    source = prior_result["boots"][phase]["raw"]
    raw, steal = graph["read_boot"](phase, cloud, reg, plan, evidence=HERE / "evidence", freeze=FREEZE,
                                    diagnostic_by_arm={"clean":"rep","inline":"rep","rep":"rep"})
    with tarfile.open(HERE / "evidence" / (phase+".tar.gz")) as arc:
        rows = list(map(json.loads, arc.extractfile("output/trials.jsonl")))
        new = telemetry(arc, rows, plan, source)
    cases = {}
    speed, overhead = [], []
    for name, arms in raw.items():
        metered = arms["rep"] + arms["clean"] + arms["inline"]
        features = metered[0]["counters"]
        require(all(r["counters"] == features for r in metered) and
                features == old_counters[name]["rep"][0]["counters"], "ordinary work or REP breakdown changed")
        t = {arm:[r["cpu_us"] for r in runs] for arm,runs in arms.items()}
        relative_clean, relative_rep = cost(t["rep"],t["clean"],t["inline"])
        speed.append(relative_clean)
        overhead.append(relative_rep)
        cases[name] = dict(cpu_us=t, instructions=features["instructions"], rep_bytes=features["rep_bytes"], **new[name],
                           inline_over_clean=str(relative_clean), inline_over_rep=str(relative_rep))
    price = Fraction(prior_result["price_work_per_repeat"])
    ratios = {}
    for label in old_plan["protocol"]["inputs"]:
        ref,*solvers = old_plan["protocol"]["solvers"]
        ref_case = cases[label+"-"+ref]
        for solver in solvers:
            key = label+"-"+solver
            candidate = cases[key]
            work = prior["work"]
            basic = Fraction(work(candidate), work(ref_case))
            adjusted = (work(candidate)+price*candidate["repeated_destinations"]) / (work(ref_case)+price*ref_case["repeated_destinations"])
            ratios[key] = dict(basic=str(basic), reuse=str(adjusted))
            if key != "train-amount-first":
                require(ratios[key] == prior_result["boots"][phase]["pairs"][key]["ratio"], "old prediction changed")
    return dict(cases=cases, ratio=ratios, steal_ticks=steal, median_inline_over_clean=str(median(speed)),
                median_inline_over_rep=str(median(overhead)), all_faster=all(v<1 for v in speed),
                overhead_pass=median(overhead) <= Fraction(5,4))


def replay():
    plan, reg = registered()
    historic = prior["replay"]()
    old_plan, old_reg = prior["registered"]()
    cloud = read(HERE / "evidence/cloud.json")
    old_cloud = read(HERE.parent / "coin_reuse/evidence/cloud.json")
    require(set(cloud) == {"primary","repeat"} and all(len({g[k] for g in [*cloud.values(), *old_cloud.values()]})==4
            for k in ("instance_id","boot_disk_id","boot_sha256")), "duplicate or missing guest")
    boots = {}
    for phase in ("primary", "repeat"):
        old_counters, _ = graph["read_boot"](phase, old_cloud[phase], old_reg, old_plan,
                                             evidence=HERE.parent / "coin_reuse/evidence", freeze=prior["FREEZE"],
                                             diagnostic_by_arm={"rep": "rep", "joint": "rep"})
        boots[phase] = verify_boot(phase, cloud[phase], plan, reg, historic, old_plan, old_counters)
    return boots


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    result = replay()
    if args.verify:
        require(result == read(args.verify), "different published inline costs")
        print("Verified 336 fresh executions, historical and inline counters, frozen clock ratios and per-case costs.")
    else:
        print(json.dumps(result,indent=2))
