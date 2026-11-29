"""Replay the two-ELF fit and score both fixed positive store prices on each boot."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
CAP = HERE.parent
graph = runpy.run_path(str(CAP / "graph_stage_cost/graph_evidence.py"))
require, sha = graph["require"], graph["sha"]
prepare = runpy.run_path(str(HERE / "prepare.py"))
FREEZE = "9d77dabb2b72b57bdd65fa64154ab037d13fe177"
REG = "24d8afb0efb0ac9087ffe7c12b0b9d282ce0c1c3d2cfb7bd857dc167585b191f"
PHASES = ("primary", "repeat")


def read(path):
    return json.loads(path.read_bytes())


def registered(payload):
    reg, plan, proto = (read(HERE / name) for name in ("registration.json", "frozen.json", "protocol.json"))
    manifest = reg["payload"]
    require(sha((HERE / "registration.json").read_bytes()) == REG and
            sha((HERE / "frozen.json").read_bytes()) == manifest["plan.json"] and plan["protocol"] == proto and
            sha((HERE / "guest.py").read_bytes()) == manifest["guest.py"] and
            plan["source_archive_sha256"] == prepare["BASE"], "changed registration")
    require(all(manifest[n] == h for n, h in plan["clients"].items()), "changed collectors")
    original = read(CAP / "coin_scale/registration.json")["payload"]
    for label, inp in proto["inputs"].items():
        data, expected = prepare["case_data"](inp["target"], inp["base"])
        for solver in proto["solvers"]:
            name = label + "-" + solver
            case = plan["cases"][name]
            elf = original.get("bin/" + solver + "-high", "9e108b0d141214314af8425125d2f238625aef08d756bf7321478100395979de")
            require(sha(data) == manifest[case["stdin"]] == case["stdin_sha256"] and
                    sha(expected) == case["expected_sha256"] and elf == manifest["bin/" + name] == case["elf_sha256"],
                    "different input, output or solver")
    # This fixed nonnegative CPP20 fit selected zero operand-byte price, so its
    # latency+bytes baseline yields the exact same solver/reference ratio as L.
    weights = read(CAP.parent / "qualified_batch_features/results.json")["models"]["latency_memory"]["nanoseconds_per_unit"]
    require(set(weights) == {"latency_x16", "memory_operand_bytes"} and
            Fraction(**weights["latency_x16"]) > 0 and Fraction(**weights["memory_operand_bytes"]) == 0,
            "different published C++ baseline")
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different guest archive")
        with tarfile.open(payload) as arc:
            require({m.name: sha(arc.extractfile(m).read()) for m in arc} == manifest, "changed guest file")
    return reg, plan


def read_boot(phase, host, reg, plan):
    arms, steal = graph["read_boot"](phase, host, reg, plan, evidence=HERE / "evidence", freeze=FREEZE,
                                     diagnostic_by_arm={"joint": "rep", "latency": "latency"})
    extra = {}
    with tarfile.open(HERE / "evidence" / (phase + ".tar.gz")) as raw:
        rows = list(map(json.loads, raw.extractfile("output/trials.jsonl")))
        names = {m.name for m in raw if m.name.startswith("output/reuse-")}
        for row in rows:
            arm, name, index, pid = row["arm"], row["case"], row["index"], row["pid"]
            if arm == "native":
                continue
            if arm == "joint":
                key = f"output/reuse-{index:03d}.json"
                names.remove(key)
                r = json.load(raw.extractfile(key))
                require(set(r) == {"store_visits", "repeated_destinations", "top_repeats", "top_pc"} and
                        all(type(v) is int and 0 <= v < 2**64 for v in r.values()) and
                        0 <= r["top_repeats"] <= r["repeated_destinations"] < r["store_visits"] and
                        bool(r["top_repeats"]) == bool(r["repeated_destinations"]) == bool(r["top_pc"]),
                        "invalid store observation")
                value = r
            else:
                records = list(map(json.loads, raw.extractfile(f"output/records-{index:03d}/process-{pid}.jsonl")))
                start, end = records
                require(start["event"] == "start" and start["memory_operand_bytes_version"] == 1 and
                        end["event"] == "end" and type(end["memory_operand_bytes"]) is int and
                        0 < end["memory_operand_bytes"] < 2**64, "invalid operand byte counter")
                value = end["memory_operand_bytes"]
            require(extra.setdefault((name, arm), value) == value, "inconsistent repeat observation")
        require(not names, "extra store observations")
    samples = {}
    for name, by_arm in arms.items():
        joint = [r["counters"] for r in by_arm["joint"]]
        latency = [r["counters"] for r in by_arm["latency"]]
        require(all(v == joint[0] for v in joint) and all(v == latency[0] for v in latency) and
                all(latency[0][k] == v for k, v in joint[0].items()), "different work across repeated modes")
        samples[name] = dict(native_us=[r["cpu_us"] for r in by_arm["native"]],
                             reuse_us=[r["cpu_us"] for r in by_arm["joint"]],
                             latency_bytes_us=[r["cpu_us"] for r in by_arm["latency"]],
                             instructions=joint[0]["instructions"], rep_bytes=joint[0]["rep_bytes"],
                             W=joint[0]["instructions"] + joint[0]["rep_bytes"], L=latency[0]["latency_x16"],
                             B=extra[name, "latency"], R=extra[name, "joint"]["repeated_destinations"])
    return samples, steal


def fit(ref, alt, baseline):
    ratio = Fraction(median(alt["native_us"]), median(ref["native_us"]))
    difference = alt["R"] - ratio * ref["R"]
    if difference == 0:
        return None
    p = (ratio * ref[baseline] - alt[baseline]) / difference
    return p if p > 0 else None


def score_ratio(ref, alt, baseline, p):
    return (alt[baseline] + p * alt["R"]) / (ref[baseline] + p * ref["R"])


def native_verdict(alt, ref, factor):
    if max(alt) <= factor * min(ref):
        return "AC"
    if min(alt) > factor * max(ref):
        return "TLE"
    return "mixed"


def panel(proto, samples, prices):
    models = {"W": ("W", Fraction(0)), "L": ("L", Fraction(0)),
              "W+R": ("W", prices["W"]), "L+R": ("L", prices["L"])}
    pairs, errors, counts = {}, {k: [] for k in models}, {k: Counter() for k in models}
    new_errors = {"W+R": [], "L": []}
    for label in proto["inputs"]:
        ref = samples[label + "-coin-first"]
        for solver in ("amount-first", "accumulator"):
            if label == "train" and solver == "amount-first":
                continue
            name = label + "-" + solver
            alt = samples[name]
            truth = Fraction(median(alt["native_us"]), median(ref["native_us"]))
            pair = dict(native_ratio=str(truth), operand_byte_ratio=str(Fraction(alt["B"], ref["B"])), models={})
            for model, (baseline, p) in models.items():
                if p is None:
                    continue
                ratio = score_ratio(ref, alt, baseline, p)
                error = ratio / truth - 1
                errors[model].append(abs(error))
                decisions = {}
                for f in proto["limit_factors"]:
                    factor = Fraction(f)
                    verdict = native_verdict(alt["native_us"], ref["native_us"], factor)
                    pred = "AC" if ratio <= factor else "TLE"
                    outcome = "mixed" if verdict == "mixed" else ("correct_" if verdict == pred else "false_") + pred
                    decisions[f] = outcome
                    counts[model][outcome] += 1
                pair["models"][model] = dict(ratio=str(ratio), error=str(error), decisions=decisions)
            if "L+R" in pair["models"]:
                for base in new_errors:
                    if base not in pair["models"]:
                        continue
                    for f, outcome in pair["models"]["L+R"]["decisions"].items():
                        if outcome.startswith("false_") and pair["models"][base]["decisions"][f].startswith("correct_"):
                            new_errors[base].append([name, f])
            pairs[name] = pair
    summaries = {k: dict(median_abs_error=str(median(vals)), within_20pct=sum(v <= Fraction(1,5) for v in vals),
                         verdicts=counts[k]) for k, vals in errors.items() if vals}
    passed = (all(k in summaries for k in ("L+R","W+R")) and summaries["L+R"]["within_20pct"] == len(pairs)
              and all(median(errors["L+R"]) < median(errors[k]) and not new_errors[k] for k in new_errors))
    return dict(pairs=pairs, models=summaries, new_wrong_cells=new_errors, passes=passed)


def replay(payload=None):
    reg, plan = registered(payload)
    hosts = read(HERE / "evidence/cloud.json")
    require(set(hosts) == set(PHASES) and all(hosts["primary"][k] != hosts["repeat"][k] for k in
            ("boot_sha256", "instance_id", "boot_disk_id")), "reused guest")
    samples, ticks = {}, {}
    for phase in PHASES:
        samples[phase], ticks[phase] = read_boot(phase, hosts[phase], reg, plan)
    for name, a in samples["primary"].items():
        require(all(a[k] == samples["repeat"][name][k] for k in ("W", "L", "B", "R")), "unstable guest counters")
    train = samples["primary"]
    prices = {k: fit(train["train-coin-first"], train["train-amount-first"], k) for k in ("W", "L")}
    boots = {p: dict(samples=samples[p], steal_ticks=ticks[p], **panel(plan["protocol"], samples[p], prices)) for p in PHASES}
    return dict(prices={k: str(v) if v is not None else None for k,v in prices.items()}, boots=boots,
                passes_both=all(b["passes"] for b in boots.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    p.add_argument("--payload", type=Path)
    args = p.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "different published scores")
        print("Verified 216 measured trials, four counter readings per case and both held-out panels.")
    else:
        print(json.dumps(result, indent=2))
