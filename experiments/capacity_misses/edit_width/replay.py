"""Reproduce the matched edit-width comparisons from raw pinned guest receipts."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
graph = runpy.run_path(str(HERE.parent / "graph_stage_cost/graph_evidence.py"))
require, sha = graph["require"], graph["sha"]
FREEZE = "7ac5f13625c2fd5cdaefcf2d0790cf61cc288387"
REGISTRATION = "34954b546547c90794d9db586b428553d0b426a6fa07b59f377e27b7da26e0f7"
FEATURES = ("W", "L", "B")


def read(path):
    return json.loads(path.read_bytes())


def registered(payload):
    reg = read(HERE / "registration.json")
    plan = read(HERE / "frozen.json")
    proto = read(HERE / "protocol.json")
    files = reg["payload"]
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            sha((HERE / "frozen.json").read_bytes()) == files["plan.json"] and
            sha((HERE / "matched.cpp").read_bytes()) == plan["source_sha256"] and
            sha((HERE / "guest.py").read_bytes()) == files["guest.py"] and
            reg["expected_rows"] == {".":243} and proto == plan["protocol"], "changed registration or source")
    solvers = [*proto["anchors"], *proto["controls"]]
    expected = [group+"-"+solver for group in proto["inputs"] for solver in solvers]
    require(list(plan["cases"]) == expected, "incomplete solver matrix")
    unique = {}
    for group in proto["inputs"]:
        cases = [plan["cases"][group+"-"+solver] for solver in solvers]
        require(len({case["expected_sha256"] for case in cases}) == 1, "different solver answers")
        for solver, case in zip(solvers, cases, strict=True):
            key = group+"-"+solver
            require(case["stdin"] == "inputs/"+group and case["stdin_sha256"] == files[case["stdin"]] and
                    case["elf_sha256"] == files["bin/"+key] == unique.setdefault(solver, case["elf_sha256"]),
                    "registered input or ELF differs")
    require(len(set(unique.values())) == 8 and unique["full16"] == unique["s16a64"],
            "historical narrow solver and matched reproducer differ")
    if payload is not None:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "unexpected guest archive")
        with tarfile.open(payload) as archive:
            require({m.name:sha(archive.extractfile(m).read()) for m in archive} == files,
                    "guest archive members differ")
    return reg, plan


def read_samples(phase, host, reg, plan):
    raw, steal = graph["read_boot"](phase, host, reg, plan, evidence=HERE / "evidence", freeze=FREEZE)
    samples = {name:dict(native_us=[], user_us=[], system_us=[], minor_faults=[], major_faults=[])
               for name in raw}
    with tarfile.open(HERE / "evidence" / (phase+".tar.gz")) as archive:
        rows = map(json.loads, archive.extractfile("output/trials.jsonl"))
        for row in rows:
            sample = samples[row["case"]]
            require(all(type(row[k]) is int and row[k] >= 0 for k in ("minor_faults","major_faults")),
                    "invalid child page-fault delta")
            if row["arm"] == "native":
                for k in ("user_us", "system_us", "minor_faults", "major_faults"):
                    sample[k].append(row[k])
                sample["native_us"].append(row["user_us"]+row["system_us"])
            elif row["arm"] == "latency":
                path = f"output/records-{row['index']:03d}/process-{row['pid']}.jsonl"
                start, end = map(json.loads, archive.extractfile(path))
                amount = end["memory_operand_bytes"]
                require(start["memory_operand_bytes_version"] == 1 and type(amount) is int and
                        0 < amount < 2**64 and sample.setdefault("B", amount) == amount,
                        "invalid or nonrepeatable operand-byte count")
    for name, arms in raw.items():
        s = samples[name]
        require(s["native_us"] == [r["cpu_us"] for r in arms["native"]], "native readings differ")
        regular = arms["rep"][0]["counters"]
        for row in arms["rep"]+arms["latency"]:
            require(all(row["counters"][k] == v for k,v in regular.items()), "nonrepeatable ordinary counters")
        s["W"] = regular["instructions"]+regular["rep_bytes"]
        values = {r["counters"]["latency_x16"] for r in arms["latency"]}
        require(len(values) == 1, "nonrepeatable latency counters")
        s["L"] = values.pop()
    return samples, steal


def ratios(a, b):
    n, d = a["native_us"], b["native_us"]
    return dict(native=Fraction(median(n),median(d)), lower=Fraction(min(n),max(d)), upper=Fraction(max(n),min(d)),
                **{k:Fraction(a[k],b[k]) for k in FEATURES})


def native_verdict(ratio, factor):
    if ratio["upper"] <= factor:
        return "AC"
    if ratio["lower"] > factor:
        return "TLE"
    return "mixed"


def evaluate(proto, samples):
    stats = {k:dict(absolute_errors=[], verdicts=Counter()) for k in FEATURES}
    contrasts, estimates, witness = {}, {}, []
    for group in proto["inputs"]:
        def sample(solver):
            return samples[group+"-"+solver]
        for label, (first,second) in proto["comparisons"].items():
            r = ratios(sample(first),sample(second))
            contrasts[group+"-"+label] = {k:str(v) for k,v in r.items()}
            ceiling = max(1,*(r[k] for k in FEATURES))
            # A nonnegative score ratio cannot exceed its largest feature ratio.
            if ceiling < Fraction(2,3)*r["lower"]:
                witness.append(dict(group=group, comparison=label, ceiling=str(ceiling),
                                    required_for_20pct=str(Fraction(2,3)*r["lower"])))
        for solver in proto["anchors"][1:]+list(proto["controls"]):
            r = ratios(sample(solver),sample("two-row"))
            result = {}
            for k, stat in stats.items():
                error = r[k]/r["native"]-1
                stat["absolute_errors"].append(abs(error))
                verdicts = {}
                for f in proto["limit_factors"]:
                    limit = Fraction(f)
                    native = native_verdict(r, limit)
                    estimated = "AC" if r[k] <= limit else "TLE"
                    outcome = "native_mixed" if native=="mixed" else ("correct_" if native==estimated else "wrong_")+estimated
                    verdicts[f] = outcome
                    stat["verdicts"][outcome] += 1
                result[k] = dict(ratio=str(r[k]), error=str(error), verdicts=verdicts)
            estimates[group+"-"+solver] = dict(native=str(r["native"]), lower=str(r["lower"]),
                                                upper=str(r["upper"]), models=result)
    accuracy = {}
    for k, stat in stats.items():
        errors = stat["absolute_errors"]
        verdicts = stat["verdicts"]
        within = sum(e <= Fraction(1,5) for e in errors)
        accuracy[k] = dict(within_20=within, pairs=len(errors), median_absolute_error=str(median(errors)),
                           worst_absolute_error=str(max(errors)), verdicts=verdicts,
                           passes=within==len(errors) and not (verdicts["wrong_AC"] or verdicts["wrong_TLE"]))
    return dict(contrasts=contrasts, reference_estimates=estimates, accuracy=accuracy,
                posthoc_nonnegative_pair_bounds=witness, samples=samples)


def replay(payload=None):
    reg, plan = registered(payload)
    hosts = read(HERE / "evidence/cloud.json")
    require(set(hosts) == {"primary","repeat"} and all(len({h[k] for h in hosts.values()}) == 2 for k in
            ("instance_id","boot_disk_id","boot_sha256")), "missing or duplicate guest")
    proto = plan["protocol"]
    boots = {}
    for phase,host in hosts.items():
        sample, steal = read_samples(phase, host, reg, plan)
        boots[phase] = dict(**evaluate(proto,sample), steal_ticks=steal)
    persistent = [label for label in proto["comparisons"]
                  if all(Fraction(boot["contrasts"][group+"-"+label]["lower"]) > Fraction(5,4)
                         for group in proto["inputs"] for boot in boots.values())]
    return dict(boots=boots, marked_slowdowns=persistent,
                qualifies_both={k:all(b["accuracy"][k]["passes"] for b in boots.values()) for k in FEATURES})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--payload", type=Path)
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "published width-panel results differ")
        print("Verified 486 process executions, 48 matched contrasts and 144 native cutoff cells.")
    else:
        print(json.dumps(result,indent=2))
