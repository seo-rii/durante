"""Frozen direct baseline/final comparison on six known and six transfer cells."""
from statistics import median

KNOWN = tuple((k, "lazy_snapshot") for k in ("dc-ordered", "dc-shuffled", "dc-braided", "dc-tree")) + (
    ("dc-tree", "rebuild"), ("dc-braided", "component_scan"),
)
TRANSFER = (("20011", "radix"), ("20011", "block8"), ("2879", "block-myers"),
            ("2879", "one-row"), ("3610093", "residue"), ("3610093", "bundles"))


def schedule():
    # Alternate cohorts to distribute them across the whole run, with both
    # client and workload order reversed on half of the repetitions.
    cells = [cell for group in zip(KNOWN, TRANSFER) for cell in group]
    orders = []
    for rep in range(4):
        group = cells[rep:] + cells[:rep]
        for g, s in (group if rep % 2 == 0 else group[::-1]):
            arms = ("reference", "candidate")
            if (rep in (1, 2)) != bool(cells.index((g, s)) % 2):
                arms = arms[::-1]
            pair = [(g, s, rep, "both", a) for a in arms]
            native = g, s, rep, "native", "native"
            orders.extend([native, *pair] if rep % 2 == 0 else [*pair, native])
    return orders


def score(rows):
    by = {(r["graph"], r["solver"], r["rep"], r["arm"]): r for r in rows}
    assert len(by) == len(rows) == 144
    cells = []
    for label, group in (("known", KNOWN), ("transfer", TRANSFER)):
        for g, s in group:
            runs = []
            for i in range(4):
                ref, cand, native = [by[g, s, i, arm] for arm in ("reference", "candidate", "native")]
                assert ref["features"] == cand["features"] and ref["terminal"] == cand["terminal"]
                values = {"rep": i, "paired_cpu_ratio": cand["cpu_ns"] / ref["cpu_ns"]}
                for arm in (ref, cand, native):
                    values[arm["arm"]] = dict(cpu_ns=arm["cpu_ns"], elapsed_ns=arm["end_ns"]-arm["start_ns"])
                runs.append(values)
            medians = {arm: median(r[arm]["cpu_ns"] for r in runs) for arm in ("reference", "candidate", "native")}
            cells.append(dict(group=label, graph=g, solver=s, runs=runs, median_cpu_ns=medians,
                              median_cpu_ratio=medians["candidate"]/medians["reference"]))
    groups = {}
    for label in ("known", "transfer", "all"):
        subset = [c for c in cells if c["group"] == label or label == "all"]
        data = [r for c in subset for r in c["runs"]]
        totals = {k: {a: sum(r[a][k] for r in data) for a in ("reference","candidate","native")}
                  for k in ("cpu_ns", "elapsed_ns")}
        cpu = totals["cpu_ns"]
        ratios = [r["paired_cpu_ratio"] for r in data]
        groups[label] = dict(totals=totals, aggregate_cpu_ratio=cpu["candidate"]/cpu["reference"],
                             min_paired_ratio=min(ratios), max_paired_ratio=max(ratios),
                             median_paired_ratio=median(ratios), median_faster_cells=sum(c["median_cpu_ratio"]<1 for c in subset))
    return dict(cells=cells, groups=groups)
