"""Replay training on one pinned boot and held-out coin-change timings on the other."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median

HERE = Path(__file__).resolve().parent
CAP = HERE.parent
guest = runpy.run_path(str(CAP / "graph_stage_cost/graph_evidence.py"))
inputs = runpy.run_path(str(HERE / "prepare.py"))
require, sha = guest["require"], guest["sha"]
FREEZE = "bbebbf4c81d4b47d8bbbed20144155288e8b1dee"
REGISTRATION = "ab556b6a5123bf83814fd7751ed42fd57ed27d44bcf4ca0dd15921bd384c7a68"
PHASES = ("primary", "repeat")


def read(path):
    return json.loads(path.read_bytes())


def registered():
    reg = read(HERE / "registration.json")
    plan = read(HERE / "frozen.json")
    files = reg["payload"]
    proto = plan["protocol"]
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            sha((HERE / "frozen.json").read_bytes()) == files["plan.json"] and
            proto == read(HERE / "protocol.json"), "changed registration")
    source = read(CAP / "path_mwis/registration.json")["payload"]
    require(files["guest.py"] == sha((CAP / "graph_stage_cost/guest.py").read_bytes()) and
            plan["client_sha256"] == files["probe.so"] == source["original.so"], "changed collector")
    for name, h in files.items():
        if name.startswith("dynamorio/") or name == "guest.sh":
            require(h == source[name], "different runner file " + name)
    for name, h in plan["source_sha256"].items():
        require(sha((HERE / name).read_bytes()) == h, "changed workload source " + name)
    for solver in proto["solvers"]:
        for label, target in proto["targets"].items():
            name = solver + "-" + label
            case = plan["cases"][name]
            data = inputs["encoded"](target, proto["denominations"])
            answer = inputs["oracle"](target, proto["denominations"])
            require(files[case["stdin"]] == case["stdin_sha256"] == sha(data) and
                    case["expected_sha256"] == sha(answer) and
                    files["bin/" + name] == case["elf_sha256"] == files["bin/" + solver + "-low"],
                    "different input, answer or executable")
    return reg, plan


def affine(x0, t0, x1, t1, x):
    require(0 < x0 < x1 and 0 < t0 < t1, "anchors must increase in work and time")
    return t0 + Fraction((t1 - t0) * (x - x0), x1 - x0)


def classify(times, estimate, limit):
    if min(times) <= limit < max(times):
        return "native_mixed"
    expected_ac = max(times) <= limit
    if (estimate <= limit) == expected_ac:
        return "correct"
    return "false_accept" if estimate <= limit else "false_timeout"


def calibration(training, validation, proto):
    by_model = {name: {"cases": {}, "counts": Counter(), "errors": []} for name in
                ("high_only", "two_anchors", "low_only", "target_size")}
    limits = [1000 * ms for ms in proto["deadlines_ms"]]
    anchors = {}
    added_errors = []
    for solver in proto["solvers"]:
        low, high = proto["training"]
        prefix = solver + "-"
        p, q = training[prefix + low], training[prefix + high]
        x0, x1 = p["instructions"], q["instructions"]
        t0, t1 = median(p["native_us"]), median(q["native_us"])
        n0, n1 = proto["targets"][low], proto["targets"][high]
        slope = Fraction(t1 - t0, x1 - x0)
        anchors[solver] = {"low_cpu_us": t0, "high_cpu_us": t1, "instruction_slope_us": str(slope),
                           "instruction_intercept_us": str(t0 - x0 * slope)}
        for label in proto["holdout"]:
            name = prefix + label
            observed = validation[name]
            native = observed["native_us"]
            x = observed["instructions"]
            estimates = {"high_only": Fraction(t1 * x, x1), "low_only": Fraction(t0 * x, x0),
                         "two_anchors": affine(x0, t0, x1, t1, x),
                         "target_size": affine(n0, t0, n1, t1, proto["targets"][label])}
            for model, estimate in estimates.items():
                require(estimate > 0, "nonpositive time prediction")
                error = estimate / median(native) - 1
                decisions = [classify(native, estimate, lim) for lim in limits]
                acc = by_model[model]
                acc["cases"][name] = dict(predicted_us=str(estimate), actual_us=median(native),
                                          relative_error=str(error), decisions=decisions)
                acc["counts"].update(decisions)
                acc["errors"].append(abs(error))
            base = by_model["high_only"]["cases"][name]["decisions"]
            candidate = by_model["two_anchors"]["cases"][name]["decisions"]
            for limit, before, after in zip(proto["deadlines_ms"], base, candidate, strict=True):
                if after.startswith("false_") and before != after:
                    added_errors.append(dict(case=name, deadline_ms=limit, before=before, after=after))
    for acc in by_model.values():
        errors = acc.pop("errors")
        acc["median_absolute_relative_error"] = str(median(errors))
        acc["within_20_percent"] = sum(e <= Fraction(1, 5) for e in errors)
    single, two = by_model["high_only"], by_model["two_anchors"]
    better = Fraction(two["median_absolute_relative_error"]) < Fraction(single["median_absolute_relative_error"])
    passed = better and two["within_20_percent"] == len(two["cases"]) and not added_errors
    return dict(anchors=anchors, models=by_model, new_errors=added_errors, meets_criterion=passed)


def replay():
    reg, plan = registered()
    proto = plan["protocol"]
    hosts = read(HERE / "evidence/cloud.json")
    require(set(hosts) == set(PHASES) and all(hosts["primary"][k] != hosts["repeat"][k]
            for k in ("instance_id", "boot_disk_id", "boot_sha256")), "reused guest")
    data, steal = {}, {}
    for phase in PHASES:
        runs, steal[phase] = guest["read_boot"](phase, hosts[phase], reg, plan, evidence=HERE / "evidence", freeze=FREEZE)
        data[phase] = {}
        for name, arms in runs.items():
            counted = {r["counters"]["instructions"] for r in arms["rep"]}
            require(len(counted) == 1 and min(counted) > 0, "instruction counter differed across repetitions")
            native = [r["cpu_us"] for r in arms["native"]]
            instrumented = [r["cpu_us"] for r in arms["rep"]]
            data[phase][name] = dict(instructions=counted.pop(), native_us=native, instrumented_us=instrumented,
                                     overhead=str(median([Fraction(t) for t in instrumented]) / median(native)))
    require(all(v["instructions"] == data["repeat"][name]["instructions"] for name, v in data["primary"].items()),
            "instruction counts differed between boots")
    cross = {phase: calibration(data[other], data[phase], proto) for phase, other in zip(PHASES, reversed(PHASES))}
    same = {phase: calibration(data[phase], data[phase], proto) for phase in PHASES}
    return dict(cross_boot=cross, same_boot=same, samples=data, steal_ticks=steal,
                passes_both_boots=all(boot["meets_criterion"] for boot in cross.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    result = replay()
    if args.verify:
        require(result == read(args.verify), "published time estimates differ")
        print("Verified 144 registered trials, both cross-boot calibrations and held-out decisions.")
    else:
        print(json.dumps(result, indent=2))
