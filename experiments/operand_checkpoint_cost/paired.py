"""Registered whole-launch comparisons on the fixed dynamic-connectivity corpus."""
from statistics import median

GRAPHS = ("dc-ordered", "dc-shuffled", "dc-braided", "dc-tree")
CELLS = tuple((g, "lazy_snapshot") for g in GRAPHS) + (
    ("dc-tree", "rebuild"), ("dc-braided", "component_scan"),
)
ARMS = ("reference", "candidate")
REPS = 4


def schedule():
    trials = []
    for rep in range(REPS):
        order = CELLS if rep % 2 == 0 else CELLS[::-1]
        for graph, solver in order:
            arms = ARMS if (rep in (0, 3)) == (CELLS.index((graph, solver)) % 2 == 0) else ARMS[::-1]
            modes = ("both",) if solver == "lazy_snapshot" else ("both", "latency", "ordinary")
            if rep % 2:
                modes = modes[::-1]
            cells = [(graph, solver, rep, mode, arm) for mode in modes for arm in arms]
            native = (graph, solver, rep, "native", "native")
            trials.extend([native, *cells] if rep % 2 == 0 else [*cells, native])
    return trials


def summarize(rows):
    by = {(r["graph"], r["solver"], r["rep"], r["mode"], r["arm"]): r for r in rows}
    assert set(by) == set(schedule()) and len(by) == len(rows)
    output = {}
    for mode in ("both", "ordinary", "latency"):
        cells = []
        for graph, solver in CELLS:
            if mode != "both" and solver == "lazy_snapshot":
                continue
            ref, opt, native, wall_ref, wall_opt = [], [], [], [], []
            for rep in range(REPS):
                r, c = [by[graph, solver, rep, mode, arm] for arm in ARMS]
                assert r["features"] == c["features"] and r["terminal"] == c["terminal"], (graph, solver, mode, rep)
                ref.append(r["cpu_ns"])
                opt.append(c["cpu_ns"])
                native.append(by[graph, solver, rep, "native", "native"]["cpu_ns"])
                wall_ref.append(r["end_ns"] - r["start_ns"])
                wall_opt.append(c["end_ns"] - c["start_ns"])
            cells.append(dict(graph=graph, solver=solver, reference_cpu_ns=ref, candidate_cpu_ns=opt,
                              native_cpu_ns=native, reference_elapsed_ns=wall_ref, candidate_elapsed_ns=wall_opt,
                              median_reference_cpu_ns=median(ref), median_candidate_cpu_ns=median(opt),
                              median_native_cpu_ns=median(native), ratio_of_median_cpu=median(opt)/median(ref),
                              paired_cpu_ratios=[o/r for o, r in zip(opt, ref)]))
        totals = {arm: sum(sum(c[arm+"_cpu_ns"]) for c in cells) for arm in (*ARMS, "native")}
        elapsed = {arm: sum(sum(c[arm+"_elapsed_ns"]) for c in cells) for arm in ARMS}
        ratios = [x for c in cells for x in c["paired_cpu_ratios"]]
        output[mode] = dict(cells=cells, total_cpu_ns=totals, total_elapsed_ns=elapsed,
                            candidate_over_reference_cpu=totals["candidate"]/totals["reference"],
                            median_paired_ratio=median(ratios), min_paired_ratio=min(ratios), max_paired_ratio=max(ratios))
    combined = output["both"]
    output["passes_cpu_gate"] = (10 * combined["total_cpu_ns"]["candidate"] <= 9 * combined["total_cpu_ns"]["reference"]
        and sum(c["ratio_of_median_cpu"] < 1 for c in combined["cells"]) >= 5
        and max(c["ratio_of_median_cpu"] for c in combined["cells"]) <= 1.05)
    return output
