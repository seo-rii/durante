"""Find matched input pairs that a nondecreasing scalar clock cannot place within 1.30×."""
from collections import defaultdict
from fractions import Fraction
import json

from . import (default_model as model, trial_client_comparison as comparison, trial_entry as entry,
               trial_operand_score, trial_operands as study)
from collect import require


# Both intervals include their endpoints, so equality at this ratio is feasible.
DISJOINT = Fraction(13, 10) ** 2


def contrast(names, timings, controls):
    """Orient by the four worker votes only. Check the other 16 native timings separately."""
    require(len(names) == len(set(names)) == 2, "expected two distributions")
    samples = {}
    for name in names:
        record = timings[name]
        require(set(record) == {"native", *comparison.CLIENTS}
                and all(len(r) == 4 for r in record.values()), "incomplete worker comparison")
        runs = controls[name]
        require(len(runs) == 2 and all(len(r) == 8 for r in runs), "incomplete native brackets")
        require(all(type(v) is int and v > 0 for r in (*record.values(), *runs) for v in r),
                "invalid timing")
        native = record["native"]
        samples[name] = [native[:2], native[2:], *(side for r in runs for side in (r[:4], r[4:]))]

    fast, slow = sorted(names, key=lambda n: (sum(timings[n]["native"]), n))
    a, b = timings[fast], timings[slow]
    worker = Fraction(sum(b["native"]), sum(a["native"]))
    ratios = [Fraction(sum(y), sum(x)) for x, y in zip(samples[fast], samples[slow], strict=True)]
    worst = Fraction(min(map(min, samples[slow])), max(map(max, samples[fast])))
    # Even the largest prediction for the slower input is no larger than the smallest for the faster one.
    reversed_order = {k: max(b[k]) <= min(a[k]) for k in comparison.CLIENTS}
    gaps = {"worker": worker, "each_group": min(ratios), "every_run": worst}
    forced = {kind: [k for k, reverse in reversed_order.items() if reverse and gap > DISJOINT]
              for kind, gap in gaps.items()}
    return dict(faster=fast, slower=slow, worker_ratio=float(worker), group_ratios=list(map(float, ratios)),
                minimum_ratio=float(worst), forced=forced)


def analyze(specs, timings, controls):
    require(len(specs) == len(timings) and {s["name"] for s in specs} == timings.keys() == controls.keys(),
            "unmatched cases")
    pairs = defaultdict(list)
    for s in specs:
        pairs[s["name"].rsplit("/", 1)[0]].append(s)
    rows = {}
    for key, group in sorted(pairs.items()):
        require(len(group) == 2 and len({r["binary"] for r in group}) == 1
                and len({r["stdin"] for r in group}) == 2, "different program or repeated input")
        rows[key] = contrast([r["name"] for r in group], timings, controls)
    counts = {kind: {k: sum(k in r["forced"][kind] for r in rows.values()) for k in comparison.CLIENTS}
              for kind in ("worker", "each_group", "every_run")}
    return dict(pairs=len(rows), counts=counts, rows=rows)


def score():
    report, frozen = trial_operand_score.score(), model.read_model()
    panels = {}
    for key, data in report["panels"].items():
        panel, specs = study.PANELS[key], study.cases(key)
        controls = defaultdict(list)
        for cpu in panel.cpus:
            checked = entry.checked(study.read(key, cpu), cpu, specs, frozen, panel)
            for name, runs in checked.items():
                controls[name].append(runs["native"])
        result = analyze(specs, data["times_ns"], controls)
        panels[key] = dict(direct_cpus=panel.cpus, **result)
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, worker_cpus=report["worker_cpus"],
                clients=dict(installed=report["installed"], **study.CLIENTS), panels=panels)


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
