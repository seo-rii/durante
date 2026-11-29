"""Reconstruct the registered store-reuse clock, its transfer and collection cost on two Milan boots."""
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
prepare = runpy.run_path(str(HERE / "prepare.py"))
require, sha = graph["require"], graph["sha"]
FREEZE = "ecebbedf93cdb02a44c099fd181d4ee770dd0dd0"
REGISTRATION = "143c6856da8bb9ac6876e5de10dd1feb038e3ace7eb52c5271c48577a8005df7"
FACTORS = (Fraction(1), Fraction(3, 2), Fraction(2), Fraction(3))


def read(path):
    return json.loads(path.read_bytes())


def registered():
    plan, reg = read(HERE / "frozen.json"), read(HERE / "registration.json")
    files = reg["payload"]
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            sha((HERE / "frozen.json").read_bytes()) == files["plan.json"] and plan["protocol"] == read(HERE / "protocol.json"),
            "changed registration or plan")
    original = read(HERE.parent / "coin_scale/registration.json")["payload"]
    for key, digest in files.items():
        if key.startswith("dynamorio/") or key in ("probe.so", "guest.sh", "base_guest.py"):
            require(digest == original["guest.py" if key == "base_guest.py" else key], "changed runtime or collector")
    for key, digest in plan["source_sha256"].items():
        require(sha((HERE / key).read_bytes()) == digest, "changed study source")
    require(files["guest.py"] == plan["source_sha256"]["guest.py"] and
            all(files[k] == v for k,v in plan["clients"].items()), "changed guest or installed clients")
    for label, spec in plan["protocol"]["inputs"].items():
        data, answer = prepare["coin_input"](spec["target"], spec["base"])
        for solver in plan["protocol"]["solvers"]:
            name = label + "-" + solver
            case = plan["cases"][name]
            elf = prepare["CONTROL"] if solver == "accumulator" else original["bin/" + solver + "-high"]
            require(files[case["stdin"]] == case["stdin_sha256"] == sha(data) and case["expected_sha256"] == sha(answer)
                    and files["bin/" + name] == case["elf_sha256"] == elf, "different ELF, input or expected answer")
    return plan, reg


def read_boot(phase, host, plan, reg):
    samples, steal = graph["read_boot"](phase, host, reg, plan, evidence=HERE / "evidence", freeze=FREEZE,
                                        diagnostic_by_arm={"rep": "rep", "joint": "rep"})
    with tarfile.open(HERE / "evidence" / (phase + ".tar.gz")) as archive:
        rows = list(map(json.loads, archive.extractfile("output/trials.jsonl")))
        names = {m.name for m in archive if m.name.startswith("output/reuse-")}
        reuse = {}
        for row in rows:
            if row["arm"] == "joint":
                filename = f"output/reuse-{row['index']:03d}.json"
                names.remove(filename)
                result = json.load(archive.extractfile(filename))
                require(set(result) == {"store_visits", "repeated_destinations", "top_repeats", "top_pc"} and
                        all(type(n) is int and 0 <= n < 2**64 for n in result.values()) and
                        result["top_repeats"] <= result["repeated_destinations"] < result["store_visits"] and
                        bool(result["repeated_destinations"]) == bool(result["top_repeats"]) == bool(result["top_pc"]),
                        "invalid store-site counts")
                name = row["case"]
                require(reuse.setdefault(name, result) == result, "store telemetry differed across repeats")
        require(not names and set(reuse) == set(samples), "missing or unexpected store telemetry")
    cases = {}
    for name, modes in samples.items():
        reps = modes["rep"] + modes["joint"]
        require(all(r["counters"] == reps[0]["counters"] for r in reps), "joint probe changed ordinary work")
        counter = reps[0]["counters"]
        cases[name] = dict(native_us=[r["cpu_us"] for r in modes["native"]],
                           rep_us=[r["cpu_us"] for r in modes["rep"]], joint_us=[r["cpu_us"] for r in modes["joint"]],
                           instructions=counter["instructions"], rep_bytes=counter["rep_bytes"], **reuse[name])
    return cases, steal


def work(case):
    return case["instructions"] + case["rep_bytes"]


def fit(ref, alt):
    ratio = Fraction(median(alt["native_us"]), median(ref["native_us"]))
    denominator = alt["repeated_destinations"] - ratio * ref["repeated_destinations"]
    coefficient = (ratio * work(ref) - work(alt)) / denominator if denominator else None
    return coefficient if coefficient is not None and coefficient > 0 else None


def verdict(ref, alt, factor):
    if max(alt) <= factor * min(ref):
        return "AC"
    if min(alt) > factor * max(ref):
        return "TLE"
    return "mixed"


def evaluate(cases, proto, price):
    pairs, errors, counts, new_errors = {}, {"basic": [], "reuse": []}, {"basic": Counter(), "reuse": Counter()}, []
    for label in proto["inputs"]:
        reference, *others = proto["solvers"]
        ref = cases[label + "-" + reference]
        for solver in others:
            key = label + "-" + solver
            if key == "train-amount-first":
                continue
            alt = cases[key]
            native = Fraction(median(alt["native_us"]), median(ref["native_us"]))
            scores = {"basic": Fraction(work(alt), work(ref))}
            if price is not None:
                scores["reuse"] = (work(alt) + price * alt["repeated_destinations"]) / (work(ref) + price * ref["repeated_destinations"])
            cells = {}
            for factor in FACTORS:
                truth = verdict(ref["native_us"], alt["native_us"], factor)
                predictions = {m:"AC" if s <= factor else "TLE" for m,s in scores.items()}
                for m, pred in predictions.items():
                    outcome = "native_mixed" if truth == "mixed" else "correct" if truth == pred else "wrong_" + pred
                    counts[m][outcome] += 1
                if truth != "mixed" and predictions["basic"] == truth and predictions.get("reuse", truth) != truth:
                    new_errors.append([key, str(factor)])
                cells[str(factor)] = dict(native=truth, **predictions)
            signed = {m:s / native - 1 for m,s in scores.items()}
            for m,v in signed.items():
                errors[m].append(abs(v))
            pairs[key] = dict(native_ratio=str(native), ratio={m:str(s) for m,s in scores.items()},
                              relative_error={m:str(v) for m,v in signed.items()}, verdicts=cells)
    medians = {m: median(es) for m,es in errors.items() if es}
    within = {m: sum(e <= Fraction(1,5) for e in es) for m,es in errors.items() if es}
    overhead = {name: Fraction(median(c["joint_us"])) / Fraction(median(c["rep_us"])) for name,c in cases.items()}
    median_overhead = median(overhead.values())
    accurate = price is not None and medians["reuse"] < medians["basic"] and within["reuse"] == len(pairs) and not new_errors
    return dict(pairs=pairs, verdict_counts=counts, new_errors=new_errors, within_20_percent=within,
                median_absolute_relative_error={m:str(v) for m,v in medians.items()}, accuracy_pass=accurate,
                joint_over_rep={n:str(v) for n,v in overhead.items()}, median_joint_over_rep=str(median_overhead),
                overhead_pass=median_overhead <= Fraction(5,4))


def replay():
    plan, reg = registered()
    cloud = read(HERE / "evidence/cloud.json")
    phases = ("primary", "repeat")
    require(set(cloud) == set(phases) and all(cloud["primary"][k] != cloud["repeat"][k] for k in
            ("boot_sha256", "instance_id", "boot_disk_id")), "two independent guests required")
    data = {p:read_boot(p, cloud[p], plan, reg) for p in phases}
    train = data["primary"][0]
    price = fit(train["train-coin-first"], train["train-amount-first"])
    boots = {p: dict(raw=cases, steal_ticks=steal, **evaluate(cases, plan["protocol"], price))
             for p,(cases,steal) in data.items()}
    return dict(price_work_per_repeat=str(price) if price is not None else None, boots=boots,
                accuracy_pass=all(b["accuracy_pass"] for b in boots.values()),
                overhead_pass=all(b["overhead_pass"] for b in boots.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    result = replay()
    if args.verify:
        require(result == read(args.verify), "different stored results")
        print("Verified 216 pinned guest executions, store telemetry, relative clocks and probe CPU cost.")
    else:
        print(json.dumps(result, indent=2))
