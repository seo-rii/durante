"""Verify the pinned guest records and score the preregistered narrow feedback feature."""
import argparse
from collections import Counter
from fractions import Fraction as F
import json
from pathlib import Path
import runpy
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
graph = runpy.run_path(str(HERE.parent / "graph_stage_cost/graph_evidence.py"))
require, sha = graph["require"], graph["sha"]
verdict = runpy.run_path(str(HERE.parent / "coin_reuse/replay.py"))["verdict"]
FREEZE = "1cb80a58f90f6a80062361dfddb983882019b4d1"
REG = "87f4eaa94e58f550418ddc769747044d9a9a058288ea4ca91d3eb80a4890ef2a"
MODES = {"rep":"rep", "joint":"rep"}


def read(name):
    return json.loads((HERE / name).read_bytes())


def registered(payload):
    p, reg = read("frozen.json"), read("registration.json")
    hashes = reg["payload"]
    require(sha((HERE / "registration.json").read_bytes()) == REG and
            sha((HERE / "frozen.json").read_bytes()) == hashes["plan.json"] and
            read("protocol.json") == p["protocol"], "changed registration or protocol")
    for filename, expected in p["source_sha256"].items():
        require(sha((HERE / filename).read_bytes()) == expected, "changed source " + filename)
    for client, expected in p["clients"].items():
        require(hashes[client] == expected, "changed client")
    require(p["original_archive"] == runpy.run_path(str(HERE / "prepare.py"))["WIDTH"] and
            reg["expected_rows"] == {".":216}, "different experiments")
    for size in p["protocol"]["inputs"]:
        elfs = set()
        for name in p["protocol"]["solvers"]:
            key = size + "-" + name
            case = p["cases"][key]
            require(case["elf_sha256"] == hashes["bin/" + key] and case["stdin"] == "inputs/" + size
                    and case["stdin_sha256"] == hashes[case["stdin"]] and case["elf_sha256"] not in elfs,
                    "unexpected ELF or input")
            elfs.add(case["elf_sha256"])
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different registered archive")
        with tarfile.open(payload) as archive:
            actual = {m.name:sha(archive.extractfile(m).read()) for m in archive}
            require(actual == hashes, "different registered members")
    return p, reg


def read_boot(phase, host, reg, plan):
    modes, steal = graph["read_boot"](phase, host, reg, plan, evidence=HERE / "evidence",
                                      freeze=FREEZE, diagnostic_by_arm=MODES)
    counts = {}
    with tarfile.open(HERE / "evidence" / (phase + ".tar.gz")) as archive:
        files = {m.name for m in archive if m.name.startswith("output/reuse-")}
        for row in map(json.loads, archive.extractfile("output/trials.jsonl")):
            if row["arm"] != "joint":
                continue
            path = f"output/reuse-{row['index']:03d}.json"
            files.remove(path)
            obj = json.load(archive.extractfile(path))
            require(set(obj) == {"pid", "feedback_visits", "other_word_loop_visits"}
                    and obj.pop("pid") == row["pid"]
                    and all(type(n) is int and 0 <= n < 2**64 for n in obj.values()),
                    "wrong counter or PID")
            require(counts.setdefault(row["case"], obj) == obj, "counter varied within case")
        require(not files and set(counts) == set(modes), "wrong set of counters")
    cases = {}
    for key, arms in modes.items():
        baseline = arms["rep"][0]["counters"]
        require(all(r["counters"] == baseline for r in arms["rep"] + arms["joint"]),
                "ordinary diagnostics changed")
        h = counts[key]["feedback_visits"]
        u = h + counts[key]["other_word_loop_visits"]
        require(u <= baseline["instructions"], "more word loop entries than executed instructions")
        cases[key] = dict(work=baseline["instructions"] + baseline["rep_bytes"], feedback=h, word=u,
                          cpu_us={arm:[r["cpu_us"] for r in runs] for arm,runs in arms.items()})
    return cases, steal


def fit(ref, alt, feature):
    ratio = F(median(alt["cpu_us"]["native"]), median(ref["cpu_us"]["native"]))
    denominator = alt[feature] - ratio * ref[feature]
    price = (ratio * ref["work"] - alt["work"]) / denominator if denominator else None
    return price if price is not None and price > 0 else None


def score(case, feature, price):
    return F(case["work"]) if feature == "work" else case["work"] + price * case[feature]


def evaluate(cases, proto, prices):
    groups, costs = {}, {}
    methods = {m:v for m,v in prices.items() if v is not None}
    errors = {m:[] for m in methods}
    outcomes = {m:Counter() for m in methods}
    regressions = {m:[] for m in methods}
    for name, c in cases.items():
        costs[name] = median(map(F, c["cpu_us"]["joint"])) / median(map(F, c["cpu_us"]["rep"]))
        size, solver = name.split("-", 1)
        if solver == "full-table" or name == "small-full16":
            continue
        ref = cases[size + "-full-table"]
        native = F(median(c["cpu_us"]["native"]), median(ref["cpu_us"]["native"]))
        ratios = {m:score(c,m,p) / score(ref,m,p) for m,p in methods.items()}
        for m,v in ratios.items():
            errors[m].append(abs(v/native-1))
        cells = {}
        for f in proto["limit_factors"]:
            factor = F(f)
            truth = verdict(ref["cpu_us"]["native"], c["cpu_us"]["native"], factor)
            pred = {m: "AC" if v <= factor else "TLE" for m,v in ratios.items()}
            for m,dec in pred.items():
                outcome = "native_mixed" if truth == "mixed" else "correct" if truth == dec else "false_" + dec
                outcomes[m][outcome] += 1
                if truth == pred["work"] and truth != dec:
                    regressions[m].append([name, f])
            cells[f] = dict(native=truth, **pred)
        groups[name] = dict(native_ratio=str(native), predicted={m:str(v) for m,v in ratios.items()},
                            relative_error={m:str(v/native-1) for m,v in ratios.items()}, cells=cells)
    med = {m:median(errs) for m,errs in errors.items()}
    within = {m:sum(e <= F(1,5) for e in errs) for m,errs in errors.items()}
    cost = median(costs.values())
    passed = ("feedback" in med and med["feedback"] < med["work"]
              and within["feedback"] == len(groups) and not regressions["feedback"])
    return dict(groups=groups, within_20=within, median_absolute_error={m:str(v) for m,v in med.items()},
                verdicts=outcomes, new_errors=regressions, accuracy_pass=passed,
                joint_over_rep={n:str(v) for n,v in costs.items()}, median_joint_over_rep=str(cost),
                overhead_pass=cost <= F(5,4))


def replay(payload=None):
    p, reg = registered(payload)
    cloud = read("evidence/cloud.json")
    require(set(cloud) == {"primary","repeat"} and all(cloud["primary"][k] != cloud["repeat"][k]
            for k in ("instance_id", "boot_disk_id", "boot_sha256")), "independent boots required")
    measured = {s:read_boot(s,h,reg,p) for s,h in cloud.items()}
    primary = measured["primary"][0]
    for name,case in primary.items():
        require(all(case[k] == measured["repeat"][0][name][k] for k in ("work","feedback","word")),
                "cross-boot diagnostic changed")
    prices = dict(work=F(0))
    for f in ("feedback","word"):
        prices[f] = fit(primary["small-full-table"], primary["small-full16"], f)
    boots = {s:dict(raw=c, steal_ticks=t, **evaluate(c,p["protocol"],prices)) for s,(c,t) in measured.items()}
    return dict(prices={m:str(v) if v is not None else None for m,v in prices.items()}, boots=boots,
                accuracy_pass=all(b["accuracy_pass"] for b in boots.values()),
                overhead_pass=all(b["overhead_pass"] for b in boots.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--payload", type=Path)
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read("results.json"), "different published results")
        print("Verified 432 pinned executions, work and word-loop counts, 40 held-out ratios and 200 deadline cells.")
    else:
        print(json.dumps(result, indent=2))
