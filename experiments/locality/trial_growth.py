"""Check work added by larger inputs, keeping raw costs and deadlines intact."""
from collections import Counter, defaultdict
from itertools import pairwise
from statistics import median

from . import default_model as model, trial_worker as worker
from collect import require

# All times here are twice the observed nanoseconds. A two-sample mean
# remains exact, including when two later worker times sum to an odd number.
DIRECT = "timer_later"
WORKER = "worker_later"


def endpoints(panels, *, axis="sizes", column=1):
    """Use only the two ends of a registered numeric axis."""
    for name, panel in panels.items():
        base, plus = (panel["arms"][k] for k in ("base", "plus"))
        require(base["timings"].keys() == plus["timings"].keys(), "different measurement grid")
        groups = defaultdict(dict)
        for label in plus["timings"]:
            params = label.split("/")
            require(0 < column < len(params), "missing numeric axis")
            size = params.pop(column)
            group = groups[tuple(params)]
            require(size.isdecimal() and int(size) not in group, "invalid size label")
            group[int(size)] = label
        edges = set()
        for sizes in groups.values():
            require(len(sizes) >= 2, "single size in comparison")
            labels = [sizes[n] for n in sorted(sizes)]
            edges.update(pairwise(labels))
        for arm in (base, plus):
            registered = arm[axis]["pairs"]
            require(len(registered) == len(edges) and set(map(tuple, registered)) == edges, "different size axis")
        for sizes in groups.values():
            yield name, sizes[min(sizes)], sizes[max(sizes)]


def rows(panels, specs, observed):
    """Join held worker and direct clocks. Keep the first readings separate."""
    files = {(s["problem"], s["label"]): s["binary_sha256"] for s in specs}
    require(len(files) == len(specs) and observed.keys() <= files.keys(), "different worker grid")
    clocks = {}
    for (name, label), pair in observed.items():
        direct = panels[name]["arms"]["base"]["timings"][label]
        readings = []
        for cpu, w, t in zip(worker.CPUS, pair, direct, strict=True):
            refs = t["references"]
            require(cpu == w["cpu"] and t["case"] == label and len(refs) >= 2 and refs[0] == w["timer"],
                    "misaligned worker or timer")
            d = {key: w[key] * 2 for key in worker.READINGS}
            d[WORKER] = w["target_x2"]
            d[DIRECT] = model.native.twice_median(refs[1:])
            readings.append(d)
        clocks[name, label] = readings

    groups = []
    missing = Counter()
    for name, a, b in endpoints(panels):
        first, last = (name, a), (name, b)
        if first not in files or last not in files:
            missing["outside_worker"] += 1
            continue
        require(files[first] == files[last], "different executable at large size")
        if first not in clocks or last not in clocks:
            missing["censored"] += 1
            continue
        groups.append((name, list(zip(clocks[first], clocks[last], strict=True))))
    return groups, missing, clocks


def within(a, b, pct=130):
    return min(a, b) > 0 and max(a, b) * 100 <= min(a, b) * pct


def comparison(groups, reference):
    readings = (*worker.READINGS, DIRECT if reference == WORKER else WORKER)
    values = {k: dict(nonpositive=0, levels=0, within_130=0, within_150=0, within_200=0) for k in readings}
    larger = clear = 0
    for _, endpoints_by_cpu in groups:
        targets = [b[reference] - a[reference] for a, b in endpoints_by_cpu]
        if min(targets) <= 0:
            continue
        larger += 1
        clear += all(4 * b[reference] >= 5 * a[reference] for a, b in endpoints_by_cpu)
        for key, counts in values.items():
            diffs = [b[key] - a[key] for a, b in endpoints_by_cpu]
            counts["nonpositive"] += min(diffs) <= 0
            counts["levels"] += all(within(r[key], r[reference]) for pair in endpoints_by_cpu for r in pair)
            for pct in (130, 150, 200):
                counts[f"within_{pct}"] += all(within(v, t, pct) for v, t in zip(diffs, targets, strict=True))
    return dict(n=len(groups), larger=larger, clear_125=clear, readings=values)


def summary(panels, specs, observed):
    groups, missing, clocks = rows(panels, specs, observed)
    by_problem = {}
    for problem in panels:
        diffs = [r[WORKER] - r[DIRECT] for (name, _), pair in clocks.items() if name == problem for r in pair]
        if not diffs:
            continue
        subset = [group for group in groups if group[0] == problem]
        by_problem[problem] = dict(cases=len(diffs) // 2, median_delta_ns=median(diffs) / 2,
                                   worker=comparison(subset, WORKER), timer=comparison(subset, DIRECT))
    all_diffs = [r[WORKER] - r[DIRECT] for pair in clocks.values() for r in pair]
    return dict(median_delta_ns=median(all_diffs) / 2 if all_diffs else None,
                outside_worker=missing["outside_worker"], censored=missing["censored"],
                worker=comparison(groups, WORKER), timer=comparison(groups, DIRECT), by_problem=by_problem)
