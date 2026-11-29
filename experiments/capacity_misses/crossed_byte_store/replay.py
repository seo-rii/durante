"""Replay a two-pair nonnegative operand-byte and store-reuse fit on held-out contest inputs."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
graph = runpy.run_path(str(HERE.parent/"graph_stage_cost/graph_evidence.py"))
require, sha = graph["require"], graph["sha"]
FREEZE = "b71684b58e23bea7ebf8cd7456631ce1651d8e9d"
REG = "25572005b0b6e6a91665954373742c23fbdc3e9dbad96bf1695f6d79f863f06f"


def read(path):
    return json.loads(path.read_bytes())


def read_boot(phase, host, reg, plan):
    data, steal = graph["read_boot"](phase, host, reg, plan, evidence=HERE/"evidence", freeze=FREEZE,
                                     diagnostic_by_arm={"joint":"rep", "latency":"latency"})
    extra = {}
    with tarfile.open(HERE/"evidence"/(phase+".tar.gz")) as f:
        for row in map(json.loads, f.extractfile("output/trials.jsonl")):
            arm, i = row["arm"], row["index"]
            if arm == "native":
                continue
            if arm == "latency":
                start, end = map(json.loads, f.extractfile(f"output/records-{i:03d}/process-{row['pid']}.jsonl"))
                v = end["memory_operand_bytes"]
                require(start["memory_operand_bytes_version"] == 1 and type(v) is int and 0 < v < 2**64,
                        "invalid operand byte count")
            else:
                hit = json.load(f.extractfile(f"output/reuse-{i:03d}.json"))
                v = hit["repeated_destinations"]
                require(type(v) is int and 0 <= hit["top_repeats"] <= v <= hit["store_visits"] < 2**64,
                        "invalid store-repeat count")
            require(extra.setdefault((row["case"],arm),v) == v, "nonrepeatable diagnostic")
    out = {}
    for name, arms in data.items():
        counter = arms["joint"][0]["counters"]
        work = counter["instructions"] + counter["rep_bytes"]
        for r in arms["latency"] + arms["joint"]:
            require(all(r["counters"][k] == v for k,v in counter.items()), "inconsistent ordinary counts")
        latency = {r["counters"]["latency_x16"] for r in arms["latency"]}
        require(len(latency) == 1, "nonrepeatable latency count")
        out[name] = dict(native_us=[r["cpu_us"] for r in arms["native"]], W=work, L=latency.pop(),
                         B=extra[name,"latency"], R=extra[name,"joint"])
    return out, steal


def equation(ref, alt):
    t = Fraction(median(alt["native_us"]), median(ref["native_us"]))
    return tuple((alt[k]-t*ref[k])/ref["W"] for k in ("W","B","R"))


def axis(rows, coord):
    denom = sum(row[coord]**2 for row in rows)
    return max(Fraction(0), -sum(row[0]*row[coord] for row in rows)/denom) if denom else Fraction(0)


def fit(rows):
    (w1,b1,r1),(w2,b2,r2) = rows
    choices = [(Fraction(0),Fraction(0)), (axis(rows,1),Fraction(0)), (Fraction(0),axis(rows,2))]
    det = b1*r2 - b2*r1
    if det:
        b, r = (r1*w2-r2*w1)/det, (b2*w1-b1*w2)/det
        if min(b,r) >= 0:
            choices.append((b,r))
    def loss(br):
        b,r = br
        return sum((w+x*b+y*r)**2 for w,x,y in rows)
    best = min(choices, key=lambda br:(loss(br),*br))
    return best, loss(best)


def evaluate(proto, samples, models):
    errors, counts, cases, new_errors = {}, {}, {}, []
    for name, (reference, *solvers) in proto["groups"].items():
        if name in ("ct","et"):
            continue
        family = "coin" if name.startswith("coin") else "edit"
        ref = samples[reference]
        for alt_name in solvers:
            alt = samples[alt_name]
            native = Fraction(median(alt["native_us"]),median(ref["native_us"]))
            outcomes = {}
            for model,(b,r) in models.items():
                ratio = (alt["W"]+b*alt["B"]+r*alt["R"])/(ref["W"]+b*ref["B"]+r*ref["R"])
                err = ratio/native-1
                errors.setdefault(family,{}).setdefault(model,[]).append(abs(err))
                decisions = {}
                for f in proto["limit_factors"]:
                    limit = Fraction(f)
                    if max(alt["native_us"]) <= limit*min(ref["native_us"]):
                        truth = "AC"
                    elif min(alt["native_us"]) > limit*max(ref["native_us"]):
                        truth = "TLE"
                    else:
                        truth = "mixed"
                    pred = "AC" if ratio <= limit else "TLE"
                    label = "native_mixed" if truth == "mixed" else ("correct_" if pred == truth else "wrong_")+pred
                    counts.setdefault(model,Counter())[label] += 1
                    decisions[f] = label
                outcomes[model] = dict(ratio=str(ratio), error=str(err), decisions=decisions)
            for f in proto["limit_factors"]:
                if (outcomes["W+R"]["decisions"][f].startswith("correct_") and
                        outcomes["W+B+R"]["decisions"][f].startswith("wrong_")):
                    new_errors.append([alt_name,f])
            cases[alt_name] = dict(native_ratio=str(native), models=outcomes)
    errors["all"] = {m: errors["coin"][m] + errors["edit"][m] for m in models}
    summary = {group:{m:dict(median_absolute_error=str(median(err)), within_20=sum(e <= Fraction(1,5) for e in err),
                              pairs=len(err)) for m,err in values.items()} for group,values in errors.items()}
    passes = (median(errors["all"]["W+B+R"]) < median(errors["all"]["W+R"]) and
              summary["all"]["W+B+R"]["within_20"] == 10 and not new_errors)
    return dict(samples=samples, cases=cases, counts=counts, new_errors=new_errors, summary=summary, passes=passes)


def posthoc(proto, samples):
    # The simple rational prices were selected using all held-out data. They
    # distinguish relative-time tolerance from an inclusive verdict cutoff.
    b, r = Fraction(113, 25), 77
    def score(x):
        return x["W"] + b*x["B"] + r*x["R"]
    errors, witnesses = [], []
    for group, (reference, *solvers) in proto["groups"].items():
        if group in ("ct", "et"):
            continue
        ref = samples[reference]
        for name in solvers:
            alt = samples[name]
            ratio = score(alt)/score(ref)
            native = Fraction(median(alt["native_us"]), median(ref["native_us"]))
            errors.append(abs(ratio/native - 1))
            # For nonnegative prices the score ratio is a weighted average
            # of coordinate ratios, including 1 for a shared intercept.
            ceiling = max([Fraction(1), *[Fraction(alt[k], ref[k]) for k in ("W","L","B","R")]])
            min_native = Fraction(min(alt["native_us"]), max(ref["native_us"]))
            for factor in map(Fraction, proto["limit_factors"]):
                if ceiling <= factor < min_native:
                    witnesses.append(dict(alternative=name, reference=reference, factor=str(factor),
                                          maximum_counter_ratio=str(ceiling), minimum_native_ratio=str(min_native)))
    return dict(within_20=sum(e <= Fraction(1,5) for e in errors), pairs=len(errors),
                worst_error=str(max(errors)), median_error=str(median(errors)), unavoidable_false_accepts=witnesses)


def replay(payload=None):
    reg,plan,proto = (read(HERE/name) for name in ("registration.json","frozen.json","protocol.json"))
    require(sha((HERE/"registration.json").read_bytes()) == REG and sha((HERE/"frozen.json").read_bytes()) == reg["payload"]["plan.json"] and
            reg["expected_rows"] == {".":162} and plan["protocol"] == proto, "different registered panel")
    for name,c in plan["cases"].items():
        require(c["elf_sha256"] == reg["payload"]["bin/"+name] and c["stdin_sha256"] == reg["payload"][c["stdin"]],
                "case and registered bytes differ")
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "unexpected payload")
        with tarfile.open(payload) as arc:
            require({m.name:sha(arc.extractfile(m).read()) for m in arc} == reg["payload"], "invalid payload manifest")
    hosts=read(HERE/"evidence/cloud.json")
    require(set(hosts) == {"primary","repeat"} and all(len({v[k] for v in hosts.values()}) == 2 for k in
            ("instance_id","boot_disk_id","boot_sha256")), "duplicate or missing guest")
    boots = {p:read_boot(p,hosts[p],reg,plan) for p in ("primary","repeat")}
    primary,_ = boots["primary"]
    rows = [equation(*(primary[n] for n in proto["groups"][group])) for group in ("ct","et")]
    br,loss = fit(rows)
    zero = Fraction(0)
    models={"W":(zero,zero), "W+R":(zero,axis(rows[:1],2)), "W+B":(axis(rows[1:],1),zero), "W+B+R":br}
    out = {p:dict(**evaluate(proto, s, models),steal_ticks=t) for p,(s,t) in boots.items()}
    return dict(training_rows=[list(map(str,row)) for row in rows], prices={m:list(map(str,v)) for m,v in models.items()},
                squared_training_loss=str(loss), boots=out, passes_both=all(b["passes"] for b in out.values()),
                posthoc=dict(byte_price="113/25", repeat_price="77", boots={p:posthoc(proto,s) for p,(s,_) in boots.items()}))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify",action="store_true")
    p.add_argument("--payload",type=Path)
    args=p.parse_args(); result=replay(args.payload)
    if args.verify:
        require(result == read(HERE/"results.json"),"cross-problem calibration differs")
        print("Verified 324 process executions, two training pairs and 100 held-out relative deadline cells.")
    else:
        print(json.dumps(result,indent=2))
