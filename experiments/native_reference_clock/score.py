"""Compare completed-run estimates with the registered Milan CPU reference."""
from collections import defaultdict
from statistics import median

METHODS = ("native", "boot", "local", "incumbent")


def split(rows):
    anchors = [r["cpu_ns"] for r in rows[:9] if r["arm"] == "anchor"]
    cells = defaultdict(list)
    if len(anchors) != 9 or len(rows) != 429:
        raise ValueError("incomplete boot")
    for i in range(9, len(rows), 3):
        left, target, right = rows[i:i+3]
        key = (target["graph"], target["solver"])
        if ([r["arm"] for r in (left,target,right)] != ["before","solution","after"] or
                left["rep"] != right["rep"] or target["rep"] != len(cells[key])):
            raise ValueError("mispaired bookend or solution")
        cells[key].append((target["cpu_ns"], (left["cpu_ns"] + right["cpu_ns"]) / 2))
    if len(cells) != 20 or any(len(s) != 7 for s in cells.values()):
        raise ValueError("incomplete solution repetitions")
    return median(anchors), cells


def side_errors(samples, reference, limit):
    return sum((x > limit) != (reference > limit) for x in samples)


def trial_summary(samples, gold):
    target = median(gold)
    deadlines = [target * .95, target * 1.05]
    stable = [d for d in deadlines if all(n <= d for n in gold) or all(n > d for n in gold)]
    return dict(median_ns=median(samples), abs_relative_error=abs(median(samples)/target - 1),
                deadline_errors=sum(side_errors(samples,target,d) for d in deadlines),
                stable_errors=sum(side_errors(samples,target,d) for d in stable),
                stable_decisions=len(samples) * len(stable))


def aggregate(cells, method):
    priced = [c["methods"][method] for c in cells if c["methods"][method] is not None]
    errors = [r["abs_relative_error"] for r in priced]
    return dict(total_cells=len(cells), priced=len(priced), within_20=sum(e <= .2 for e in errors),
                median_abs_error=median(errors) if errors else None, worst_abs_error=max(errors,default=None),
                boundary_decisions=14*len(priced), boundary_errors=sum(r["deadline_errors"] for r in priced),
                stable_decisions=sum(r["stable_decisions"] for r in priced), stable_errors=sum(r["stable_errors"] for r in priced))


def rechecks(samples, gold):
    target = median(gold)
    out = dict(stable=0,first_errors=0,adaptive_errors=0,three_errors=0,adaptive_extra_runs=0)
    for limit in (.95*target,1.05*target):
        if min(gold) <= limit < max(gold):
            continue
        out["stable"] += 1
        first = samples[0]
        triple = median(samples[:3])
        retry = abs(first-limit) <= .05*limit
        out["adaptive_extra_runs"] += 2 * retry
        for method, value in (("first",first),("three",triple),("adaptive",triple if retry else first)):
            out[method+"_errors"] += side_errors([value],target,limit)
    return out


def score(groups, cases):
    anchor, primary = split(groups["primary"])
    by_key = {(c["case"], c["solver"]): c for c in cases}
    if set(by_key) != set(primary):
        raise ValueError("unregistered primary cell")
    result = {}
    for phase in ("repeat","cross"):
        host_anchor, groups_at_host = split(groups[phase])
        if groups_at_host.keys() != primary.keys():
            raise ValueError("unregistered test cell")
        cells = []
        retry_totals = defaultdict(int)
        for key, rows in sorted(groups_at_host.items()):
            registration = by_key[key]
            gold = [s for s,_ in primary[key]]
            raw = [s for s,_ in rows]
            fixed = registration["incumbent_ns"]
            estimates = dict(native=raw, boot=[s*anchor/host_anchor for s in raw],
                             local=[s*anchor/b for s,b in rows], incumbent=None if fixed is None else [fixed]*7)
            cell_retry = rechecks(raw,gold)
            for k,v in cell_retry.items():
                retry_totals[k] += v
            cells.append(dict(case=key[0], solver=key[1], problem=registration["problem"], reference_ns=median(gold),
                              rechecks=cell_retry, methods={m:trial_summary(s,gold) if s is not None else None for m,s in estimates.items()}))
        all_samples = [r for series in groups_at_host.values() for r in series]
        priced = [c for c in cells if c["methods"]["incumbent"] is not None]
        result[phase] = dict(cells=cells, primary_anchor_ns=anchor, host_anchor_ns=host_anchor,
                             overall={m:aggregate(cells,m) for m in METHODS}, priced_subset={m:aggregate(priced,m) for m in METHODS},
                             unknown_subset={m:aggregate([c for c in cells if c not in priced],m) for m in METHODS},
                             by_problem={p:{m:aggregate([c for c in cells if c["problem"]==p],m) for m in METHODS}
                                         for p in sorted({c["problem"] for c in cells})},
                             adaptive=dict(retry_totals), bookended_cpu_ratio=sum(s+2*b for s,b in all_samples)/sum(s for s,b in all_samples))
    gates={}
    for method in ("boot","local"):
        gates[method]=all(b["overall"][method]["median_abs_error"] < b["overall"]["native"]["median_abs_error"] and
                          b["overall"][method]["stable_errors"] < b["overall"]["native"]["stable_errors"] for b in result.values())
    return dict(boots=result, normalization_passes=gates)
